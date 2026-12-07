"""Ad hoc nets: one wire per connection, the part selects on them and their checks
(D9, D12, D23, D24)."""

import ipxact
import xactflow

from .helpers import (
	_check_name,
	_overlaps,
	_port_range,
	_port_text,
	_range_text,
	_resolver,
	_runs,
	_top_slice,
)
from .port_maps import _check_interconnection, _top_pieces
from .references import (
	_ad_hoc_references,
	_check_external,
	_check_reference,
	_is_structured,
	_selection,
)
from .structured import _structured_connections


def _ad_hoc_names(linked):
	"""The names of the design's ad hoc connections, in design order, but for those that reach a
	structured port, which are _structured_connections' (step 9b). linked.ad_hoc_connections
	leaves out a connection that reaches no instance port, such as one that ties a top output."""
	return [
		connection.name for connection in linked.design.ad_hoc_connections
		if not _is_structured(linked, connection.name)
	]


def _ad_hoc_keys(linked, name):
	"""The ports an ad hoc connection touches, as keys: (instance name, port name, bits) for an
	instance's port, where bits is None for the whole port or the (left, right) the connection
	selects (_selection), and (None, port name, bits) for a top port."""
	keys = []
	for reference in _ad_hoc_references(linked, name):
		_check_reference(name, reference)
		bits = _selection(linked, name, reference)
		keys.append((reference.instance.instance_name, reference.port.name, bits))
	for external in linked.ad_hoc_external_ports.get(name, []):
		_check_external(name, external)
		keys.append((None, external.port.name, _selection(linked, name, external)))
	return keys


def _ad_hoc_groups(linked):
	"""The ad hoc connections grouped into nets, where connections that share a port, an
	instance's or a top port (_ad_hoc_keys), directly or through other connections, are one net.
	Each group lists connection names in design order from its first one. A tied connection is
	in no net: its ports are tied on their own (step 7c, _ties)."""
	by_port = {}
	tied = _tied_connections(linked)
	names = [name for name in _ad_hoc_names(linked) if name not in tied]
	for name in names:
		for key in _ad_hoc_keys(linked, name):
			by_port.setdefault(key, []).append(name)
	groups = []
	seen = set()
	for name in names:
		if name in seen:
			continue
		group = [name]
		seen.add(name)
		for member in group:
			for key in _ad_hoc_keys(linked, member):
				for other in by_port[key]:
					if other not in seen:
						seen.add(other)
						group.append(other)
		groups.append(group)
	return groups


def _tied_connections(linked):
	"""The names of the design's ad hoc connections that have a tiedValue (step 7c)."""
	return {
		connection.name for connection in linked.design.ad_hoc_connections
		if connection.tied_value is not None
	}


def _check_tied_ports(linked):
	"""Refuse a port, or bits of it, that a tied ad hoc connection ties and that another ad hoc
	connection also reaches at the same bits, tied or not (step 7c decision 6, by bits since step
	7d): a port takes one expression, and the standard does not say which would win. Bits that
	partly overlap are refused in _check_overlaps, and a tied port on a bus net in _bus_nets."""
	tied = _tied_connections(linked)
	owners = {}
	for name in _ad_hoc_names(linked):
		if name in tied:
			for key in _ad_hoc_keys(linked, name):
				owners.setdefault(key, name)
	for name in _ad_hoc_names(linked):
		for key in _ad_hoc_keys(linked, name):
			owner = owners.get(key)
			if owner is not None and owner != name:
				instance, port, bits = key
				where = _port_text(instance, port, bits)
				verb = "is" if bits is None else "are"
				raise ValueError(
					f"{where} {verb} tied by ad hoc connection '{owner}' and {verb} also in ad hoc "
					f"connection '{name}': a tied port can't be in another connection"
				)


def _check_overlaps(linked):
	"""Refuse ad hoc connections that reach one port, an instance's or a top port (step 7e
	decision 4), at bits that partly overlap (step 7d decision 4): connections at the same bits
	are one net (_ad_hoc_groups), and ones at separate bits are joined at an instance port
	(_port_expression) or are separate slices of a top port, but the standard does not say what
	a partial overlap means. A port connected whole overlaps every part of it."""
	reached = {}
	for name in _ad_hoc_names(linked):
		for instance, port, bits in _ad_hoc_keys(linked, name):
			ranges = reached.setdefault((instance, port), {})
			for other, first in ranges.items():
				if other == bits:
					continue
				if _overlaps(other, bits):
					who = (
						f"ad hoc connection '{name}' reaches" if first == name
						else f"ad hoc connections '{first}' and '{name}' reach"
					)
					raise ValueError(
						f"{who} {_port_text(instance, port, None)} at bits that partly overlap "
						f"({_range_text(other)} and {_range_text(bits)}): only the same bits or "
						"separate ones are supported"
					)
			ranges.setdefault(bits, name)


def _ad_hoc_nets(linked):
	"""The ad hoc nets (steps 4 and 5): the (net name, width) of each net to declare as a wire, in
	design order, and instance name -> {port name -> {bits -> net name}}, with bits None for the
	whole port (_selection). Connections that share a port at the same bits are one net
	(_ad_hoc_groups), and bits that partly overlap are refused (_check_overlaps); a port listed
	twice is written once. A net that reaches a top port is that port, or the slice of it the
	connection selects (step 7e decision 1, _top_slice): it is not declared, as the module header
	declares the port. A net that reaches two top ports, or two slices, is refused. Any other net
	is named after its first connection in design order. The ports on a net must have the same bit
	order; the same width is SCR 6.24, which XactFlow checks (D42). Any mix of directions is
	accepted (the nets are wires). Every bit of a top output must be reached (step 7e decision 5).
	A tied connection makes no net (_ties), and a port it ties may be in no other connection
	(_check_tied_ports). What rtlgen can't write yet is refused in _check_reference and
	_check_external. A connection that reaches a structured port is _structured_connections' (step
	9b): its instance port is connected whole to its top port."""
	nets = []
	ports = {}
	sources = {}
	for ad_hoc in linked.design.ad_hoc_connections:
		if ad_hoc.name in sources:
			raise ValueError(
				f"design {linked.vlnv} has two ad hoc connections named '{ad_hoc.name}': "
				"names must be unique"
			)
		sources[ad_hoc.name] = ad_hoc
	_check_overlaps(linked)
	_check_tied_ports(linked)
	structured, structured_top, structured_nets = _structured_connections(linked)
	model = linked.component.model or ipxact.Model()
	top_resolve = xactflow.parameter_resolver(linked.component.parameters)
	top_names = {
		port.name for port in model.ports
		if port.wire is None or port.wire.direction is not ipxact.Direction.PHANTOM
	}
	reached = {}  # top port name -> [bits of it that a connection reaches]
	for group in _ad_hoc_groups(linked):
		top_ports = {}  # (top port name, bits) -> the port
		for member in group:
			for external in linked.ad_hoc_external_ports.get(member, []):
				bits = _selection(linked, member, external)
				top_ports.setdefault((external.port.name, bits), external.port)
		for port_name, bits in top_ports:
			reached.setdefault(port_name, []).append(bits)
		if len(top_ports) > 1:
			raise ValueError(
				"the net of ad hoc connection(s) " + ", ".join(f"'{m}'" for m in group)
				+ " joins top ports " + ", ".join(f"'{_top_slice(*key)}'" for key in top_ports)
				+ ": a net between top ports is not supported yet"
			)
		if top_ports:
			(_, top_bits), top_port = next(iter(top_ports.items()))
			name = _top_slice(top_port.name, top_bits)
		else:
			name = group[0]
			_check_name(name, f"ad hoc connection name '{name}' in design {linked.vlnv}")
			if name in top_names:
				raise ValueError(
					f"ad hoc connection '{name}' has the same name as a top port: "
					"its net and the port would clash in the module"
				)
			if name in linked.instances:
				raise ValueError(
					f"ad hoc connection '{name}' has the same name as an instance: its net and the "
					"instance would clash in the module"
				)
		references = []
		selections = []
		for member in group:
			for reference in _ad_hoc_references(linked, member):
				_check_reference(member, reference)
				references.append(reference)
				selections.append(_selection(linked, member, reference))
			for external in linked.ad_hoc_external_ports.get(member, []):
				_check_external(member, external)
		shapes = []
		for reference, bits in zip(references, selections):
			bounds = bits if bits is not None else _port_range(
				reference.port,
				_resolver(reference.instance),
				f"instance '{reference.instance.instance_name}'",
			)
			if bounds is None:
				width = 1
			else:
				left, right = bounds
				width = abs(left - right) + 1
			shapes.append((f"{reference.instance.instance_name}.{reference.port.name}", bounds, width))
		if top_ports:
			bounds = top_bits if top_bits is not None else _port_range(
				top_port, top_resolve, f"component {linked.component.vlnv}"
			)
			if bounds is None:
				width = 1
			else:
				left, right = bounds
				width = abs(left - right) + 1
			shapes.append((f"top port {top_port.name}", bounds, width))
		if len(group) == 1:
			label = f"ad hoc connection '{group[0]}'"
		else:
			label = (
				"ad hoc connections " + ", ".join(f"'{m}'" for m in group)
				+ " (one net: they share a port)"
			)
		listed = ", ".join(
			f"{where} " + (f"[{bounds[0]}:{bounds[1]}]" if bounds else "1 bit")
			for where, bounds, width in shapes
		)
		if len({bounds[0] > bounds[1] for where, bounds, width in shapes if width > 1}) > 1:
			raise ValueError(
				f"{label} joins ports with opposite bit orders ({listed}): "
				"not supported yet"
			)
		if top_ports:
			# Decision 8: a top input is driven from outside, so no instance output may drive
			# it; a top output needs an instance output or inout to drive it. A top inout
			# takes any mix.
			drivers = [
				f"{reference.instance.instance_name}.{reference.port.name}"
				for reference in references
				if reference.port.wire.direction is ipxact.Direction.OUT
			]
			inouts = [
				reference for reference in references
				if reference.port.wire.direction is ipxact.Direction.INOUT
			]
			if top_port.wire.direction is ipxact.Direction.IN and drivers:
				raise ValueError(
					f"{label} drives top input '{name}' from instance output(s) "
					f"{', '.join(drivers)}: the input is driven from outside the module"
				)
			if top_port.wire.direction is ipxact.Direction.OUT and not (drivers or inouts):
				raise ValueError(
					f"{label} reaches top output '{name}', but no output or inout "
					"drives it: drive it, or tie it with a tiedValue in a connection of its own"
				)
		if not top_ports:
			nets.append((name, width))
		for reference, bits in zip(references, selections):
			instance_ports = ports.setdefault(reference.instance.instance_name, {})
			instance_ports.setdefault(reference.port.name, {})[bits] = name
	for member in _tied_connections(linked):  # tied to a value, or left open on purpose (step 7c)
		for external in linked.ad_hoc_external_ports.get(member, []):
			reached.setdefault(external.port.name, []).append(_selection(linked, member, external))
	for interconnection in linked.interconnections:  # through a top bus interface (step 8c)
		if interconnection.hier_interfaces:
			_check_interconnection(linked, interconnection)
			for pieces in _top_pieces(linked, interconnection).values():
				for port, bits, carried in pieces:
					reached.setdefault(port.name, []).append(bits)
	for instance, connected in structured.items():
		for port_name, net in connected.items():
			ports.setdefault(instance, {})[port_name] = {None: net}
	for port in model.ports:
		if port.structured is not None and port.structured.direction is ipxact.Direction.OUT:
			if port.name not in structured_top:  # step 9b decision 4
				raise ValueError(
					f"top output '{port.name}' of component {linked.component.vlnv} is not reached "
					"by any connection, so nothing drives it: connect it"
				)
			continue
		if not port.wire or port.wire.direction is not ipxact.Direction.OUT:
			continue
		where = f"top output '{port.name}' of component {linked.component.vlnv}"
		selections = reached.get(port.name)
		if not selections:
			raise ValueError(
				f"{where} is not reached by any connection, so nothing drives it: connect it, or "
				"tie it with an ad hoc connection's tiedValue (a value or 'open')"
			)
		if None in selections:
			continue
		bounds = _port_range(port, top_resolve, f"component {linked.component.vlnv}")
		missing = [bits for bits, covered in _runs(bounds, selections) if not covered]
		if missing:  # step 7e decision 5
			raise ValueError(
				f"{where}: bits {', '.join(_range_text(bits) for bits in missing)} are not "
				"reached by any connection, so nothing drives them: connect them, or tie them "
				"with an ad hoc connection's tiedValue (a value or 'open')"
			)
	return nets + structured_nets, ports


def _ad_hoc_drivers(linked):
	"""For each ad hoc connection in a net (_ad_hoc_groups), the (instance name, port name, bits)
	of every instance output and inout on its net."""
	drivers = {}
	for group in _ad_hoc_groups(linked):
		found = [
			(
				reference.instance.instance_name, reference.port.name,
				_selection(linked, member, reference),
			)
			for member in group
			for reference in _ad_hoc_references(linked, member)
			if reference.port.wire.direction in (ipxact.Direction.OUT, ipxact.Direction.INOUT)
		]
		for member in group:
			drivers[member] = found
	return drivers


def _ad_hoc_bits(linked):
	"""The bits of instance ports that ad hoc connections reach: (instance name, port name) ->
	[(bits, connection)], with bits None for the whole port (_ad_hoc_keys)."""
	ad_hoc_bits = {}
	for connection in _ad_hoc_names(linked):
		for instance, port, bits in _ad_hoc_keys(linked, connection):
			if instance is not None:
				ad_hoc_bits.setdefault((instance, port), []).append((bits, connection))
	return ad_hoc_bits
