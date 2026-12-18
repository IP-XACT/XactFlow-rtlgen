__version__ = "0.6.0"

from pathlib import Path

import ipxact
import xactflow

from .helpers import _MARKER
from .ad_hoc import _ad_hoc_nets
from .bus import _bus_nets
from .wiring import _assign_lines, _port_connections
from .components import (
	_instance_instantiation,
	_instance_lines,
	_module_name,
	_module_of,
	_sub_design,
	_top_port_lines,
)
from .address import _package_text, _windows

__all__ = ["RtlExporter", "__version__"]


class RtlExporter(xactflow.Exporter):
	name = "rtlgen"

	def export(self, library, output_dir, **options):
		if options:
			raise ValueError(f"unknown options: {', '.join(options)}")

		designs = list(library.targets(ipxact.Design))
		if not designs:
			raise TypeError("needs a design to export, such as a design XML file")
		if len(designs) > 1:
			raise ValueError(f"can export one design at a time, got {len(designs)}")
		design = designs[0]

		if next(library.targets(ipxact.DesignConfiguration), None) is not None:
			raise ValueError("design configurations are not supported yet")

		errors = [d for d in library.diagnostics if d.severity is xactflow.Severity.ERROR]
		if errors:  # anywhere in the library, as the xactflow CLI refuses
			raise ValueError(
				"the library has errors: "
				+ "; ".join(f"{d.message} ({d.location})" for d in errors)
			)

		linked = xactflow.link(design, library)
		errors = [d for d in linked.diagnostics if d.severity is xactflow.Severity.ERROR]
		if errors:
			raise ValueError("the design does not link: " + "; ".join(d.message for d in errors))

		modules = _modules(linked)
		output_dir = Path(output_dir)
		output_dir.mkdir(parents=True, exist_ok=True)
		for module_name, text in modules:  # D2 for every file before any is written
			_check_ours(output_dir / f"{module_name}.sv")
		for module_name, text in modules:
			_write(output_dir / f"{module_name}.sv", text)


def _modules(linked):
	"""The modules to write for a linked design: its own, then one for each hierarchical component
	below it, depth first in design order, each generated once however often it is instantiated, as
	[(module name, text)]; then, in the same order, the address-map package of each of them that
	has decoders (_package_text), as [(package name, text)]. Refused, naming both sides: two
	components that give one module name, and a generated module named like a leaf module
	instantiated anywhere in the hierarchy; and a package named like a generated or leaf module.
	XactFlow refuses a hierarchy that loops back to a component above (SCR 1.42), when the top
	design links. Every refusal of a level refuses the whole export, so nothing is written."""
	modules = {}  # module name -> (component VLNV, text)
	leaves = {}  # leaf module name -> where it is instantiated
	packages = {}  # package name -> (module name, text)

	def visit(linked):
		module_name = _module_name(linked)
		owner = linked.component.vlnv
		if module_name in modules:
			if modules[module_name][0] != owner:
				raise ValueError(
					f"components {modules[module_name][0]} and {owner} both give module "
					f"'{module_name}': one file per module can't hold both"
				)
			return
		subs = []
		for instance in linked.instances.values():
			sub = _sub_design(linked, instance)
			if sub is None:
				leaf = _module_of(instance.component, _instance_instantiation(instance))
				where = f"instance '{instance.instance_name}' in design {linked.vlnv}"
				leaves.setdefault(leaf, where)
				continue
			subs.append(sub)
		modules[module_name] = (owner, _module_text(linked, module_name))
		windows = _windows(linked)
		if windows:
			package = f"{module_name}_addr_map_pkg"
			packages[package] = (module_name, _package_text(linked, package, windows))
		for sub in subs:
			visit(sub)

	visit(linked)
	for leaf, where in leaves.items():
		if leaf in modules:
			raise ValueError(
				f"module '{leaf}' is generated from component {modules[leaf][0]} and also "
				f"instantiated as a leaf module by {where}: two modules would share the name"
			)
	for package, (module_name, text) in packages.items():
		if package in modules or package in leaves:
			what = "generated" if package in modules else f"instantiated by {leaves[package]}"
			raise ValueError(
				f"the address-map package of module '{module_name}' is named '{package}', like a "
				f"module {what}: the two would share a name"
			)
	return [(module_name, text) for module_name, (owner, text) in modules.items()] + [
		(package, text) for package, (module_name, text) in packages.items()
	]


def _module_text(linked, module_name):
	"""The text of the module generated for a linked design, named module_name (D1): the header
	with its ports, then the ad hoc nets, the wires of open port bits, the bus nets, the assigns
	and the instances, each section after a one-line comment and a blank line (D51). A bus net
	group's comment names the two bus interfaces it joins."""
	port_lines = _top_port_lines(linked)
	nets, _ = _ad_hoc_nets(linked)
	_, unused = _port_connections(linked)
	groups, _ = _bus_nets(linked)
	ends = {
		interconnection.name: " <-> ".join(
			f"{end.instance.instance_name}.{end.bus_interface.name}"
			for end in interconnection.endpoints
		)
		for interconnection in linked.interconnections
		if not interconnection.hier_interfaces  # no bus nets (_bus_wiring)
	}
	sections = []
	if nets:
		sections.append("  // Ad hoc nets\n" + _wire_lines(nets))
	if unused:
		sections.append("  // Open port bits\n" + _wire_lines(unused))
	if groups:
		sections.append("  // Bus nets\n" + "\n".join(
			f"  // {name}: {ends[name]}\n" + _wire_lines(bus) for name, bus in groups
		))
	assign_lines = _assign_lines(linked)
	if assign_lines:
		sections.append("  // Assignments\n" + assign_lines)
	instances = _instance_lines(linked)
	if instances:
		sections.append("  // Instances\n" + instances)
	if port_lines:
		header = f"module {module_name} (\n" + ",\n".join(port_lines) + "\n);\n"
	else:
		header = f"module {module_name};\n"
	body = "".join(f"\n{section}" for section in sections)
	return f"{_MARKER} from {linked.vlnv}. Do not edit.\n{header}{body}endmodule\n"


def _wire_lines(nets):
	return "".join(_wire_line(net, width) for net, width in nets)


def _wire_line(net, width):
	"""'  wire [W-1:0] <net>;', or with no range for one bit (D12); for a structured net, whose
	width is its type, '  <type> <net>;' with no 'wire', as for a structured top port."""
	if isinstance(width, str):
		return f"  {width} {net};\n"
	return f"  wire [{width - 1}:0] {net};\n" if width > 1 else f"  wire {net};\n"


def _write(path, text):
	"""Write a generated file, refusing to overwrite a file rtlgen did not write (D2)."""
	_check_ours(path)
	path.write_text(text)


def _check_ours(path):
	"""Refuse a path that holds a file rtlgen did not write (D2)."""
	if path.exists():
		with path.open(errors="replace") as existing:
			first_line = existing.readline()
		if not first_line.startswith(_MARKER):
			raise ValueError(
				f"{path} exists and was not written by rtlgen (its first line is not "
				f"'{_MARKER} ...'): not overwriting it"
			)
