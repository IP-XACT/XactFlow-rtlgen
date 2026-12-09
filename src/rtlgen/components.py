"""The module and its instances: module names, views, sub-designs, the top's ports and
the instance lines, with their open ports (D1, D4, D14, D21, D28, D29)."""

import ipxact
import xactflow

from .helpers import _check_name, _port_range, _resolver, _structured_type
from .parameters import _module_parameter_lines
from .wiring import _port_connections


def _instance_lines(linked):
	"""Each instance, in design order: '  <module> <instance> ();', with its module parameters one
	per line in '#( ... )' and its ports one per line in '( ... )', in the component's port order,
	when it has any: a connected or tied port with what _port_connections gives (a net, a constant,
	a concatenation for a port connected in parts), an open one as '.<port>()' (_open_port). A
	hierarchical instance is written with the module of its sub-design (_sub_design), which has no
	parameters."""
	connections, _ = _port_connections(linked)
	lines = ""
	for instance in linked.instances.values():
		_check_name(
			instance.instance_name,
			f"instance name '{instance.instance_name}' in design {linked.vlnv}",
		)
		sub = _sub_design(linked, instance)
		if sub is None:
			instantiation = _instance_instantiation(instance)
			parameters = _module_parameter_lines(instance, instantiation)
			module_name = _module_of(instance.component, instantiation)
		else:
			parameters = []
			module_name = _module_name(sub)
		connected = connections.get(instance.instance_name, {})
		port_lines = []
		for port in instance.component.model.ports:
			if port.name in connected:
				port_lines.append(f"    .{port.name}({connected[port.name]})")
			elif _open_port(instance, port):
				port_lines.append(f"    .{port.name}()")
		lines += f"  {module_name}"
		if parameters:
			lines += " #(\n" + ",\n".join(parameters) + "\n  )"
		lines += f" {instance.instance_name}"
		if port_lines:
			lines += " (\n" + ",\n".join(port_lines) + "\n  );\n"
		else:
			lines += " ();\n"
	return lines


def _open_port(instance, port):
	"""Whether an open port of an instance, one that no connection reaches, is written as
	'.<port>()'. An output or an inout is, and a structured output. A phantom port is left out, as
	it is not in the module. An input is refused, as it would float, and so are a transactional
	port, a structured port rtlgen can't write (_structured_type) and an array port."""
	where = f"port '{port.name}' of instance '{instance.instance_name}'"
	if port.structured is not None:
		_structured_type(port, where, _resolver(instance))
	elif port.wire is None:
		raise ValueError(f"{where} is not a wire port: transactional ports are not supported yet")
	elif port.wire.direction is ipxact.Direction.PHANTOM:
		return False
	if port.arrays:
		raise ValueError(f"{where} is an array: port arrays are not supported yet")
	_check_name(port.name, f"port name '{port.name}' of instance '{instance.instance_name}'")
	if port.structured is not None and port.structured.direction is ipxact.Direction.IN:
		raise ValueError(
			f"{where} is an input that no connection reaches, so it would float: connect it"
		)
	if port.wire is not None and port.wire.direction is ipxact.Direction.IN:
		raise ValueError(
			f"{where} is an input that no connection reaches, so it would float: connect it, "
			"or tie it with an ad hoc connection's tiedValue (a value, 'default' or 'open')"
		)
	return True


def _module_name(linked):
	"""The name of the module generated for a linked design, as D1 decides it: the module that the
	views instantiating the design name (_module_of), or the component's VLNV name for such a view
	with no componentInstantiationRef, as Kactus2 writes hierarchical components. Refuses the top's
	own parameters (D8)."""
	if linked.design.parameters:
		raise ValueError(
			f"design {linked.vlnv} has parameters of its own: the top's parameters are not "
			"supported yet"
		)
	component = linked.component
	if component is None:  # D1
		raise ValueError(
			f"no component in the library holds design {linked.vlnv}: add the component that "
			"holds it (with archidesc, the --then component output)"
		)
	model = component.model or ipxact.Model()
	design_instantiations = {i.name: i for i in model.design_instantiations}
	component_instantiations = {i.name: i for i in model.component_instantiations}

	# View name -> module name, for each view whose designInstantiationRef leads to the
	# design, each of which must give a name (D1).
	names = {}
	for view in model.views:
		design_instantiation = design_instantiations.get(view.design_instantiation_ref)
		if design_instantiation is None or design_instantiation.design_ref.vlnv != linked.vlnv:
			continue
		where = f"view '{view.name}' of component {component.vlnv}"
		if view.component_instantiation_ref is None:
			names[view.name] = component.vlnv.name
			continue
		instantiation = _component_instantiation(view, component_instantiations, where)
		if instantiation.module_parameters:
			raise ValueError(
				f"{where} gives the top module parameters: the top's parameters are not "
				"supported yet"
			)
		names[view.name] = _module_of(component, instantiation)

	if not names:  # D1
		raise ValueError(
			f"no view of component {component.vlnv} instantiates design {linked.vlnv} through a "
			"designInstantiationRef (a view through a design configuration is not supported yet)"
		)
	if len(set(names.values())) > 1:  # D1
		listed = ", ".join(f"view '{view}' gives '{name}'" for view, name in names.items())
		raise ValueError(
			f"the views of component {component.vlnv} instantiating design {linked.vlnv} give "
			f"different module names: {listed}"
		)
	module_name = next(iter(names.values()))
	_check_name(module_name, f"module name '{module_name}' from component {component.vlnv}")
	return module_name


def _top_views(linked):
	"""(view name, language) for each view of the containing component that instantiates the
	design through its designInstantiationRef, as _module_name finds them (D1). The language is its
	component instantiation's, lowercase, '' when it has none or the view names none."""
	model = linked.component.model or ipxact.Model()
	design_instantiations = {i.name: i for i in model.design_instantiations}
	component_instantiations = {i.name: i for i in model.component_instantiations}
	views = []
	for view in model.views:
		design_instantiation = design_instantiations.get(view.design_instantiation_ref)
		if design_instantiation is None or design_instantiation.design_ref.vlnv != linked.vlnv:
			continue
		instantiation = component_instantiations.get(view.component_instantiation_ref)
		language = (instantiation.language or "") if instantiation is not None else ""
		views.append((view.name, language.strip().lower()))
	return views


def _wire_type(port, views, where):
	"""The type a top wire port is declared with (D46): for each view in views, the typeName of the
	port's wireTypeDef for that view (one with that view in its viewRefs, or with none, which
	applies to every view, C.29) when it is 'logic' or 'wire'. A port with no wireTypeDef, or with
	no typeName or another one, such as a typedef, takes the view's language default (IEEE 1685-2022
	6.15.11.2, Table 7): 'logic' for SystemVerilog, 'wire' for Verilog. 'wire' too for no language,
	where the standard presumes no default, and for any other, whose default is not a SystemVerilog
	type (VHDL's std_logic). An inout is always 'wire': it must be a net, and a wire carries logic
	values. Refused: wireTypeDefs that leave the view out, which removes the port from it (C.29),
	and views that give different types."""
	types = {}
	for view, language in views:
		default = "logic" if language == "systemverilog" else "wire"
		definitions = port.wire.wire_type_defs
		if not definitions:
			types[view] = default
			continue
		definition = next(
			(d for d in definitions if not d.view_refs or view in [r.value for r in d.view_refs]),
			None,
		)
		if definition is None:
			raise ValueError(
				f"{where} has wireTypeDefs for other views only, so it is not in view '{view}' "
				"(IEEE 1685-2022 C.29): ports that only some views have are not supported yet"
			)
		type_name = (definition.type_name or "").strip()
		types[view] = type_name if type_name in ("logic", "wire") else default
	if len(set(types.values())) > 1:
		listed = ", ".join(f"view '{view}' gives '{name}'" for view, name in types.items())
		raise ValueError(f"the views give {where} different types: {listed}")
	if port.wire.direction is ipxact.Direction.INOUT:
		return "wire"
	return next(iter(types.values()), "wire")


def _top_port_lines(linked):
	"""The module header's port lines, '  <direction> <type> [<left>:<right>] <name>' (no range for
	one bit): one for each port of the containing component, connected or not, in its order, with
	its bounds worked out with the component's parameters and kept as they are (D14), and its type
	'logic' or 'wire' as the component gives it (D46, _wire_type). A structured port is
	'  <direction> <typeName> <name>', with no 'wire', so that a type with 2-state members can be
	declared. A phantom port is not in the module, so it is left out. A port rtlgen can't declare
	yet is refused: a transactional port, a structured port _structured_type refuses, an array, one
	with several vectors (in _port_range), or one whose name is not a legal identifier or is an
	instance's (D16, D17)."""
	component = linked.component
	model = component.model or ipxact.Model()
	resolve = xactflow.parameter_resolver(component.parameters)
	views = _top_views(linked)
	lines = []
	dir_kws = {
		ipxact.Direction.IN: "input",
		ipxact.Direction.OUT: "output",
		ipxact.Direction.INOUT: "inout",
	}
	for port in model.ports:
		where = f"top port '{port.name}' of component {component.vlnv}"
		if port.structured is not None:
			type_name, _ = _structured_type(port, where, resolve)
		elif port.wire is None:
			raise ValueError(
				f"{where} is not a wire port: transactional ports are not supported yet"
			)
		elif port.wire.direction is ipxact.Direction.PHANTOM:
			continue
		_check_name(port.name, f"top port name '{port.name}' of component {component.vlnv}")
		if port.name in linked.instances:
			raise ValueError(
				f"top port '{port.name}' of component {component.vlnv} has the same name as "
				"an instance: the port and the instance would clash in the module"
			)
		if port.arrays:
			raise ValueError(
				f"top port '{port.name}' of component {component.vlnv} is an array: "
				"port arrays are not supported yet"
			)
		if port.structured is not None:
			lines.append(f"  {dir_kws[port.structured.direction]} {type_name} {port.name}")
			continue
		bounds = _port_range(port, resolve, f"component {component.vlnv}")
		if bounds is None:
			range_text = ""
		else:
			left, right = bounds
			range_text = f" [{left}:{right}]"
		wire_type = _wire_type(port, views, f"top port '{port.name}' of component {component.vlnv}")
		lines.append(f"  {dir_kws[port.wire.direction]} {wire_type}{range_text} {port.name}")
	return lines


def _instance_instantiation(instance):
	"""The component instantiation a leaf instance instantiates: the one its component's views with
	a componentInstantiationRef lead to, which names the module (D4, _module_of). A hierarchical
	instance is _sub_design's."""
	component = instance.component
	model = component.model or ipxact.Model()
	component_instantiations = {i.name: i for i in model.component_instantiations}
	who = f"component {component.vlnv} (instance '{instance.instance_name}')"

	# View name -> component instantiation, for each view with a componentInstantiationRef. A
	# view with none (documentation, say) is skipped.
	chosen = {}
	for view in model.views:
		if view.component_instantiation_ref is None:
			continue
		where = f"view '{view.name}' of {who}"
		component_instantiation = _component_instantiation(view, component_instantiations, where)
		# Only SystemVerilog, compared ignoring case. A missing language is accepted.
		language = (component_instantiation.language or "").strip()
		if language and language.lower() != "systemverilog":
			raise ValueError(
				f"component instantiation '{component_instantiation.name}' of {where} is in "
				f"language '{language}': only SystemVerilog is supported"
			)
		# IEEE 1685-2022: a virtual component "shall not be netlisted". Refused for now.
		if component_instantiation.is_virtual:
			raise ValueError(
				f"component instantiation '{component_instantiation.name}' of {where} is virtual "
				"(isVirtual): virtual components are not supported yet"
			)
		chosen[view.name] = component_instantiation

	if not chosen:
		raise ValueError(
			f"no view of {who} has a componentInstantiationRef, so nothing names its module"
		)
	names = {view: _module_of(component, i) for view, i in chosen.items()}
	if len(set(names.values())) > 1:
		listed = ", ".join(f"view '{view}' gives '{name}'" for view, name in names.items())
		raise ValueError(f"the views of {who} give different module names: {listed}")
	parameter_lines = {view: _module_parameter_lines(instance, i) for view, i in chosen.items()}
	if len({tuple(lines) for lines in parameter_lines.values()}) > 1:
		listed = "; ".join(
			f"view '{view}' gives {', '.join(line.strip() for line in lines) or 'none'}"
			for view, lines in parameter_lines.items()
		)
		raise ValueError(f"the views of {who} give different module parameters: {listed}")
	instantiation = next(iter(chosen.values()))
	module_name = _module_of(component, instantiation)
	_check_name(module_name, f"module name '{module_name}' of {who}")
	return instantiation


def _sub_design(linked, instance):
	"""For a hierarchical instance, its component's design linked against that component, so that
	it can be generated as a module of its own; None for a leaf instance. A component is
	hierarchical when a view references a design. Refused, naming the views: a view that reaches
	its design only through a design configuration, views that reference different designs, and a
	component that also has a view naming only an RTL module, as choosing needs a design
	configuration. A view with a designConfigurationInstantiationRef next to its
	designInstantiationRef uses the design. Parameter values for the sub-design are refused: on the
	instance and on the design instantiation. XactFlow refuses a design that is not in the library
	when the design above links (SCR 1.5)."""
	component = instance.component
	model = component.model or ipxact.Model()
	who = f"component {component.vlnv} (instance '{instance.instance_name}')"
	hierarchical = [
		view for view in model.views
		if view.design_instantiation_ref or view.design_configuration_instantiation_ref
	]
	if not hierarchical:
		return None
	design_instantiations = {i.name: i for i in model.design_instantiations}
	designs = {}
	for view in hierarchical:
		where = f"view '{view.name}' of {who}"
		if view.design_instantiation_ref is None:
			raise ValueError(
				f"{where} reaches its design only through a design configuration "
				"(designConfigurationInstantiationRef): design configurations are not supported yet"
			)
		design_instantiation = design_instantiations.get(view.design_instantiation_ref)
		if design_instantiation is None:
			raise ValueError(
				f"{where} refers to design instantiation '{view.design_instantiation_ref}', which "
				"the component does not have"
			)
		if design_instantiation.design_ref.config_element_values:
			raise ValueError(
				f"design instantiation '{design_instantiation.name}' of {where} sets parameter "
				"values of its design (configurableElementValues): parameters of a sub-design are "
				"not supported yet"
			)
		designs[view.name] = design_instantiation.design_ref.vlnv
	rtl = [
		view.name for view in model.views
		if view.component_instantiation_ref and view not in hierarchical
	]
	if rtl:
		raise ValueError(
			f"{who} has hierarchical view(s) {', '.join(repr(name) for name in designs)} and "
			f"view(s) {', '.join(repr(name) for name in rtl)} naming only an RTL module: choosing "
			"one needs a design configuration, which is not supported yet"
		)
	if len(set(designs.values())) > 1:
		listed = ", ".join(f"view '{view}' gives {vlnv}" for view, vlnv in designs.items())
		raise ValueError(f"the views of {who} reference different designs: {listed}")
	if instance.source.component_ref.config_element_values:
		raise ValueError(
			f"instance '{instance.instance_name}' sets parameter values of its hierarchical "
			f"component {component.vlnv} (configurableElementValues): parameters of a sub-design "
			"are not supported yet"
		)
	vlnv = next(iter(designs.values()))
	design = linked.library.get_design(vlnv)  # not in the library: XactFlow refuses it (SCR 1.5)
	sub = xactflow.link(design, linked.library, component=component)
	errors = [d for d in sub.diagnostics if d.severity is xactflow.Severity.ERROR]
	if errors:
		raise ValueError(
			f"design {vlnv} of {who} does not link: " + "; ".join(d.message for d in errors)
		)
	return sub


def _component_instantiation(view, component_instantiations, where):
	"""The component instantiation a view's componentInstantiationRef names, refusing one that does
	not exist (D1, and D4 for instances). One with no moduleName is accepted: the module is then
	the component's VLNV name (_module_of)."""
	component_instantiation = component_instantiations.get(view.component_instantiation_ref)
	if component_instantiation is None:
		raise ValueError(
			f"{where} refers to component instantiation "
			f"'{view.component_instantiation_ref}', which the component does not have"
		)
	return component_instantiation


def _module_of(component, instantiation):
	"""The module a component instantiation names: its moduleName, or the component's VLNV name
	when it has none, as IEEE 1685-2022 6.15.3.2 f says."""
	return instantiation.module_name or component.vlnv.name
