"""The decoders' address windows and the address-map package (D38 to D40)."""

import ipxact

from .helpers import _MARKER, _check_name, _resolver, _whole_number


def _package_text(linked, package, windows):
	"""The address-map package, named package, of a linked design with decoders: for each decoder
	in design order, a comment '  // <instance>: <component VLNV>' (D51), then for each of its
	windows (_windows) '<INSTANCE>_<INTERFACE>_BASE', '_SIZE' and '_END', END being BASE + SIZE,
	the first address after the window, each a 'localparam longint unsigned' in 64-bit hex, with
	every '=' of the package in one column (D51).
	Refused, naming the window: a name that is not a simple identifier (D5), two windows that give
	one name, and an END that does not fit 64 bits."""
	blocks = []
	owners = {}
	for instance, decoder in windows.items():
		lines = [(f"  // {instance}: {linked.instances[instance].component.vlnv}", None)]
		for interface, base, size in decoder:
			where = f"window '{interface}' of instance '{instance}'"
			end = base + size
			if end >= 1 << 64:
				raise ValueError(
					f"{where} ends at {end:#x}, which does not fit the package's 64-bit constants"
				)
			prefix = f"{instance}_{interface}".upper()
			_check_name(prefix, f"constant name '{prefix}_BASE' of {where}")
			if prefix in owners:
				raise ValueError(
					f"{where} and {owners[prefix]} both give the constants '{prefix}_BASE', "
					"'_SIZE' and '_END'"
				)
			owners[prefix] = where
			for suffix, value in (("BASE", base), ("SIZE", size), ("END", end)):
				lines.append((f"  localparam longint unsigned {prefix}_{suffix}", f"64'h{value:x}"))
		blocks.append(lines)
	# Every '=' of the package in one column (D51).
	column = max(len(left) for lines in blocks for left, value in lines if value is not None)
	blocks = [
		"".join(
			f"{left}\n" if value is None else f"{left.ljust(column)} = {value};\n"
			for left, value in lines
		)
		for lines in blocks
	]
	return (
		f"{_MARKER} from {linked.vlnv}. Do not edit.\npackage {package};\n"
		+ "\n".join(blocks) + "endpackage\n"
	)


def _windows(linked):
	"""The address windows of the decoders among a design's instances: instance name -> [(bus
	interface name, base, size)], in design order, and each decoder's windows in its component's
	bus interface order. A decoder is an instance whose component has a target interface with
	transparentBridge elements: addresses pass through it unchanged (IEEE 1685-2022 6.7.6.2). Its
	windows are the initiator interfaces those bridges reference, each with its baseAddress, the
	base, and the range of the address space its addressSpaceRef names, the size (6.7.5.2, 13.5),
	worked out with the instance's parameter values (_resolver). Refused, naming the instance and
	the interface: an opaque bridge (a subspaceMap in a memory map of the component), an initiator
	with no addressSpaceRef or no baseAddress, an addressSpaceRef that names no address space of
	the component, addressUnitBits other than 8, and a base or range that cannot be worked out, is
	not a whole number, or is negative (the base) or 0 (the range). XactFlow refuses a bridge to an
	interface that is not an initiator (SCR 3.6)."""
	windows = {}
	for name, instance in linked.instances.items():
		component = instance.component
		where = f"instance '{name}' (component {component.vlnv})"
		for memory_map in component.memory_maps:
			for item in memory_map.items:
				if isinstance(item, ipxact.SubspaceMap):
					raise ValueError(
						f"{where}: memory map '{memory_map.name}' maps initiator interface "
						f"'{item.initiator_ref}' in a subspaceMap, an opaque bridge: only "
						"transparent bridges are supported"
					)
		bridged = {
			bridge.initiator_ref
			for bus_interface in component.bus_interfaces
			if bus_interface.target is not None
			for bridge in bus_interface.target.transparent_bridges
		}
		if not bridged:
			continue
		resolve = _resolver(instance)
		spaces = {space.name: space for space in component.address_spaces}
		windows[name] = [
			_window(where, bus_interface, spaces, resolve)
			for bus_interface in component.bus_interfaces
			if bus_interface.name in bridged
		]
	return windows


def _window(where, bus_interface, spaces, resolve):
	"""The window of a bridged initiator interface, bus_interface, of a decoder (_windows): its
	name, base and size."""
	where = f"{where}: initiator interface '{bus_interface.name}'"
	initiator = bus_interface.initiator
	if initiator.address_space_ref is None:
		raise ValueError(f"{where} is bridged to but has no addressSpaceRef, so no window")
	if initiator.base_address is None:
		raise ValueError(f"{where} has no baseAddress, so its window has no start")
	space = spaces.get(initiator.address_space_ref)
	if space is None:
		raise ValueError(
			f"{where} names address space '{initiator.address_space_ref}', which the component "
			"does not have"
		)
	if space.address_unit_bits is not None:
		text = space.address_unit_bits.value.strip()
		what = f"{where}: its address space's addressUnitBits {text}"
		bits = _whole_number(text, resolve, what, "addressUnitBits")
		if bits != 8:
			raise ValueError(
				f"{where}: its address space '{space.name}' has addressUnitBits {bits}: only 8 is "
				"supported"
			)
	text = initiator.base_address.value.strip()
	base = _whole_number(text, resolve, f"{where}: its baseAddress {text}", "an address")
	text = space.range.value.strip()
	what = f"{where}: the range {text} of address space '{space.name}'"
	size = _whole_number(text, resolve, what, "a range")
	if size == 0:
		raise ValueError(f"{where}: address space '{space.name}' has a range of 0")
	return bus_interface.name, base, size
