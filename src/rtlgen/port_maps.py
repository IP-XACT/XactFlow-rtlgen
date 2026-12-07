"""The port maps of the bus interfaces an interconnection joins, and the checks on
an interconnection (D20, D26, D27)."""

import ipxact
import xactflow

from .helpers import (
	_check_name,
	_overlaps,
	_part_select_bits,
	_port_range,
	_range_bounds,
	_range_text,
	_resolver,
)


def _end_pieces(interconnection, end):
	"""_port_map_pieces for an instance's end of an interconnection, worked out with the
	instance's parameters."""
	instance = end.instance.instance_name
	where = (
		f"bus interface '{end.bus_interface.name}' of instance '{instance}' in interconnection "
		f"'{interconnection.name}'"
	)
	return _port_map_pieces(
		where, end.bus_interface, end.source.exclude_ports, end.instance.component.model.ports,
		_resolver(end.instance), f"instance '{instance}'",
	)


def _top_pieces(linked, interconnection):
	"""_port_map_pieces for the bus interface of the top that an interconnection's hierInterface
	names (step 8c), worked out with the containing component's parameters (D14)."""
	component = linked.component
	model = component.model or ipxact.Model()
	return _port_map_pieces(
		_top_where(linked, interconnection), interconnection.hier_interfaces[0].bus_interface, [],
		model.ports, xactflow.parameter_resolver(component.parameters),
		f"component {component.vlnv}",
	)


def _top_where(linked, interconnection):
	"""Where the bus interface of the top that an interconnection's hierInterface names is."""
	return (
		f"bus interface '{interconnection.hier_interfaces[0].bus_interface.name}' of the top "
		f"component {linked.component.vlnv} in interconnection '{interconnection.name}'"
	)


def _port_map_pieces(where, bus_interface, excluded, ports, resolve, owner):
	"""The port maps of a bus interface, an instance's or the top's (step 8c), by logical port,
	in port-map order: logical port -> [(physical port, bits, (left, right))], with bits None for
	the whole physical port or the (left, right) its partSelect selects, and (left, right) the
	logical bits it carries (step 7g). ports are its component's, and resolve and owner work out
	and name them: the port maps are in the component, so they are worked out with its
	parameters, as port widths are (decision 4, D12). The partSelect follows step 7d
	(_part_select_bits), the logical range _logical_bits. Logical bits mapped twice are refused
	(SCR 6.20); physical bits mapped twice are refused in _add_bus_piece. Informative port maps
	and those of the excluded ports are left out (_wired_port_maps, step 7h)."""
	ports = {port.name: port for port in ports}
	pieces = {}
	for port_map in _wired_port_maps(bus_interface, excluded):
		logical = port_map.logical_port
		port = ports[port_map.physical_port]
		maps = f"{where} maps logical port '{logical}'"
		bits = None
		if port_map.part_select is not None:
			bits = _part_select_bits(
				port_map.part_select, port, resolve, owner, resolve,
				f"{maps} to part of port '{port.name}'",
			)
		bounds = bits if bits is not None else _port_range(port, resolve, owner)
		width = 1 if bounds is None else abs(bounds[0] - bounds[1]) + 1
		carried = _logical_bits(port_map, width, resolve, maps)
		for other_port, other_bits, other in pieces.get(logical, []):
			if _overlaps(carried, other):
				raise ValueError(
					f"{maps} twice at logical bits that overlap ({_range_text(other)} and "
					f"{_range_text(carried)}): each logical bit is mapped once (SCR 6.20)"
				)
		pieces.setdefault(logical, []).append((port, bits, carried))
	return pieces


def _logical_bits(port_map, width, resolve, maps):
	"""The logical bits (left, right) a port map carries for width physical bits (step 7g
	decisions 4 and 5): its logical range, or [width-1:0] when it has none (IEEE 1685-2022 B.1.7
	b). A logical range must work out to whole numbers of 0 or more, run down, and have as many
	bits as the physical side (SCR 6.18), with maps leading the message."""
	if port_map.logical_range is None:
		return (width - 1, 0)
	left, right = _range_bounds(port_map.logical_range, resolve, f"{maps} (logical range)")
	if left < right:
		raise ValueError(
			f"{maps} as logical bits [{left}:{right}], an ascending range: not supported yet"
		)
	if left - right + 1 != width:
		raise ValueError(
			f"{maps} as logical bits [{left}:{right}] ({left - right + 1} bits) to {width} "
			f"physical bit{'s' * (width > 1)}: they must be as many (SCR 6.18)"
		)
	return (left, right)


def _check_interconnection(linked, interconnection):
	"""Refuse an interconnection that rtlgen can't wire yet (D20 items 2 and 3). Since step 8c an
	interconnection may reach a bus interface of the top through a hierInterface: with one
	instance's bus interface of the same mode, an initiator or a target (IEEE 1685-2022 SCR 2.4
	to 2.9), the top's bus interface checked as an instance's is."""
	name = interconnection.name
	ends = interconnection.endpoints
	if interconnection.hier_interfaces:
		tops = interconnection.hier_interfaces
		if len(ends) != 1 or len(tops) != 1:
			raise ValueError(
				f"interconnection '{name}' joins {len(ends)} instance bus interface(s) and "
				f"{len(tops)} of the top: only one of each is supported (no broadcast)"
			)
		end, top = ends[0], tops[0].bus_interface
		modes = (ipxact.InterfaceMode.INITIATOR, ipxact.InterfaceMode.TARGET)
		if end.bus_interface.mode is not top.mode or top.mode not in modes:
			raise ValueError(
				f"interconnection '{name}' joins {end.instance.instance_name}."
				f"{end.bus_interface.name} ({end.bus_interface.mode.value}) with bus interface "
				f"'{top.name}' of the top ({top.mode.value}): only an initiator with an initiator, "
				"or a target with a target, is supported (IEEE 1685-2022 SCR 2.4 to 2.9)"
			)
		where = _top_where(linked, interconnection)
		count = len(top.abstraction_types)
		if count != 1:
			raise ValueError(f"{where} has {count} abstractionTypes: only one is supported yet")
		model = linked.component.model or ipxact.Model()
		_check_port_maps(where, top, [], model.ports, f"component {linked.component.vlnv}")
	elif len(ends) != 2:
		raise ValueError(
			f"interconnection '{name}' has {len(ends)} "
			"active interfaces: only two are supported (no broadcast)"
		)
	else:
		modes = {end.bus_interface.mode for end in ends}
		if modes != {ipxact.InterfaceMode.INITIATOR, ipxact.InterfaceMode.TARGET}:
			listed = " and ".join(
				f"{end.instance.instance_name}.{end.bus_interface.name} "
				f"({end.bus_interface.mode.value})"
				for end in ends
			)
			raise ValueError(
				f"interconnection '{name}' joins {listed}: only an initiator with a target is "
				"supported yet"
			)
	for end in interconnection.endpoints:
		where = (
			f"bus interface '{end.bus_interface.name}' of instance "
			f"'{end.instance.instance_name}' in interconnection '{name}'"
		)
		count = len(end.bus_interface.abstraction_types)
		if count != 1:
			raise ValueError(
				f"{where} has {count} abstractionTypes: only one is supported yet"
			)
		port_maps = end.bus_interface.abstraction_types[0].port_maps
		mapped = {port_map.physical_port for port_map in port_maps}
		for excluded in end.source.exclude_ports:
			if excluded.value not in mapped:
				raise ValueError(
					f"{where} excludes port '{excluded.value}', which no port map of it uses: an "
					"excluded port must be in one (IEEE 1685-2022 7.4.2)"
				)
		_check_port_maps(
			where, end.bus_interface, end.source.exclude_ports, end.instance.component.model.ports,
			f"instance '{end.instance.instance_name}'",
		)


def _wired_port_maps(bus_interface, excluded):
	"""The port maps of an interconnection's end that take part in its connections (step 7h): all
	but an informative one, which makes no connection to its physical port (IEEE 1685-2022
	6.7.3.2 d), and those of a physical port the end excludes, which are treated as if they were
	not in the port maps (7.4.2). A logical port they leave out counts as mapped by the other end
	only (step 7f). excluded are the end's excludePorts; a bus interface of the top has none."""
	excluded = {port.value for port in excluded}
	return [
		port_map for port_map in bus_interface.abstraction_types[0].port_maps
		if not port_map.is_informative and port_map.physical_port not in excluded
	]


def _check_port_maps(where, bus_interface, excluded, ports, owner):
	"""Refuse a port map of a bus interface, an instance's or the top's (step 8c), that rtlgen
	can't wire yet (D20 item 4), ports being its component's, which owner names. Ranges,
	partSelects and repeated maps are checked in _port_map_pieces (step 7g). Informative and
	excluded port maps are left out, as they connect nothing (_wired_port_maps, step 7h)."""
	ports = {port.name: port for port in ports}
	for port_map in _wired_port_maps(bus_interface, excluded):
		logical = port_map.logical_port
		physical = port_map.physical_port
		maps = f"{where} maps logical port '{logical}'"
		if port_map.logical_tie_off is not None:
			raise ValueError(
				f"{maps} to a constant (logicalTieOff): tie-offs are not supported yet"
			)
		if port_map.invert:
			raise ValueError(f"{maps} inverted (invert): not supported yet")
		if port_map.sub_port_refs:
			raise ValueError(
				f"{maps} to a sub-port of port '{physical}' (subPortReference): "
				"sub-ports of structured ports are not supported yet"
			)
		port = ports.get(physical)
		if port is None:
			raise ValueError(
				f"{maps} to port '{physical}', which the component does not have (SCR 2.19)"
			)
		_check_name(physical, f"port name '{physical}' of {owner}")
		if port.wire is None:
			raise ValueError(
				f"{maps} to port '{physical}', which is not a wire port: a port map to a "
				"transactional or structured port is not supported yet"
			)
		if port.wire.direction is ipxact.Direction.PHANTOM:
			raise ValueError(
				f"{maps} to port '{physical}', which is phantom: it is not in the module"
			)
		if port.arrays:
			raise ValueError(
				f"{maps} to port '{physical}', which is an array: port arrays are not supported yet"
			)
