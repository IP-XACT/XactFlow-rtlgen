"""The wiring: port connections, ad hoc nets, part selects and ties, bus nets, the top's bus
interfaces and structured nets. One module, as these parts call each other both ways
(an output on a bus net and in an ad hoc connection, D33, for example)."""

import ipxact
import xactflow

from .helpers import (
	_check_name,
	_port_range,
	_range_bounds,
	_resolver,
	_structured_type,
	_whole_number,
)


def _port_connections(linked):
	"""What each instance port is connected to (steps 4 to 7d), instance name -> {port name ->
	expression}, and the (name, width) of each unused wire to declare for open bits of a port
	connected in parts (step 7d decisions 5 and 6), in instance and port order. A port connected
	whole is written with its net or constant, and one connected in parts with a concatenation
	(_port_expression)."""
	nets, ad_hoc = _ad_hoc_nets(linked)
	groups, bus = _bus_nets(linked)
	ties, _ = _ties(linked)
	model = linked.component.model or ipxact.Model()
	taken = {
		port.name: f"top port '{port.name}'" for port in model.ports
		if port.wire is None or port.wire.direction is not ipxact.Direction.PHANTOM
	}
	taken.update({name: f"instance '{name}'" for name in linked.instances})
	taken.update({net: f"ad hoc net '{net}'" for net, width in nets})
	for interconnection, bus_nets in groups:
		taken.update({net: f"bus net '{net}'" for net, width in bus_nets})
	connections = {}
	unused = []
	for instance in linked.instances.values():
		name = instance.instance_name
		for port in instance.component.model.ports:
			pieces = {
				**ad_hoc.get(name, {}).get(port.name, {}),
				**ties.get(name, {}).get(port.name, {}),
			}
			pieces.update(bus.get(name, {}).get(port.name, {}))
			if pieces:
				expression = _port_expression(instance, port, pieces, unused, taken)
				connections.setdefault(name, {})[port.name] = expression
	return connections, unused


def _port_expression(instance, port, pieces, unused, taken):
	"""What an instance port is connected to, from its pieces, {bits: expression}, where bits is
	None for the whole port or the (left, right) a connection selects (_selection): the whole
	port's expression, or a concatenation of the pieces from the port's left bit down (step 7d
	decision 1). A run of bits that no connection reaches is refused on an input, as it would
	float, and gets an unused wire on an output or inout (decision 5), as do bits tied 'open'
	(expression None, decision 6)."""
	if None in pieces:
		return pieces[None]
	name = instance.instance_name
	bounds = _port_range(port, _resolver(instance), f"instance '{name}'")
	parts = []
	for bits, reached in _runs(bounds, pieces):
		if not reached:
			if port.wire.direction is ipxact.Direction.IN:
				raise ValueError(
					f"{_port_text(name, port.name, bits)}, an input, are reached by no connection, "
					"so they would float: connect them, or tie them with an ad hoc connection's "
					"tiedValue"
				)
			parts.append(_unused_wire(name, port.name, bits, unused, taken))
		elif pieces[bits] is None:  # tied 'open'
			parts.append(_unused_wire(name, port.name, bits, unused, taken))
		else:
			parts.append(pieces[bits])
	return "{" + ", ".join(parts) + "}"


def _runs(bounds, selections):
	"""The bits of a port with bounds (left, right), from its left bit down, as runs (bits,
	reached): each (left, right) in selections, which must not overlap, with reached True, and
	each run of bits between them that none covers, with reached False."""
	left, right = bounds
	step = -1 if left > right else 1
	order = list(range(left, right + step, step))
	owner = {}
	for bits in selections:
		for bit in range(bits[0], bits[1] + step, step):
			owner[bit] = bits
	runs = []
	index = 0
	while index < len(order):
		bits = owner.get(order[index])
		if bits is None:
			end = index
			while end + 1 < len(order) and order[end + 1] not in owner:
				end += 1
			runs.append(((order[index], order[end]), False))
			index = end + 1
		else:
			runs.append((bits, True))
			index += abs(bits[0] - bits[1]) + 1
	return runs


def _unused_wire(instance, port, bits, unused, taken):
	"""The unused wire '<instance>_<port>_<left>_<right>' that fills open bits of a port
	connected in parts (step 7d decisions 5 and 6), added to unused. A name that another one in
	the module has (taken) is refused."""
	name = f"{instance}_{port}_{bits[0]}_{bits[1]}"
	what = f"the unused wire '{name}' for {_port_text(instance, port, bits)}"
	if name in taken:
		raise ValueError(
			f"{what} has the same name as {taken[name]}: they would clash in the module"
		)
	taken[name] = what
	unused.append((name, abs(bits[0] - bits[1]) + 1))
	return name


def _port_text(instance, port, bits):
	""""port '<port>' of instance '<instance>'", or "top port '<port>'" for instance None, led by
	"bits [<left>:<right>] of " for part of it."""
	text = f"top port '{port}'" if instance is None else f"port '{port}' of instance '{instance}'"
	return text if bits is None else f"bits [{bits[0]}:{bits[1]}] of {text}"


def _top_slice(port, bits):
	"""How a top port, or the bits of it a connection selects, is written in the module: '<port>',
	'<port>[<left>:<right>]', or '<port>[<bit>]' for one bit (step 7e decision 1)."""
	if bits is None:
		return port
	if bits[0] == bits[1]:
		return f"{port}[{bits[0]}]"
	return f"{port}[{bits[0]}:{bits[1]}]"


def _ad_hoc_names(linked):
	"""The names of the design's ad hoc connections, in design order, but for those that reach a
	structured port, which are _structured_connections' (step 9b). linked.ad_hoc_connections
	leaves out a connection that reaches no instance port, such as one that ties a top output."""
	return [
		connection.name for connection in linked.design.ad_hoc_connections
		if not _is_structured(linked, connection.name)
	]


def _is_structured(linked, name):
	"""Whether an ad hoc connection reaches a structured port, an instance's or a top port."""
	return any(
		reference.port.structured is not None for reference in _ad_hoc_references(linked, name)
	) or any(
		external.port.structured is not None
		for external in linked.ad_hoc_external_ports.get(name, [])
	)


def _ad_hoc_references(linked, name):
	"""The instance-port references of an ad hoc connection: none for one that reaches only top
	ports."""
	return linked.ad_hoc_connections.get(name, [])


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


def _selection(linked, connection, reference):
	"""The bits of its port that a port reference of an ad hoc connection selects (step 7d
	decision 3, and step 7e decision 3 for a top port): None for the whole port, or (left, right)
	in the port's numbering. The range is in the design, so its bounds are worked out with the
	design's parameters (IEEE 1685-2022 E.3.7), and the port's own with its instance's, or with
	the containing component's for a top port (D14). They must be whole numbers inside the
	port's bounds, running the same way as them (decision 2), or one bit. A range that covers the
	whole port is the whole port. Indices, a partSelect with no range and one on a port with no
	vector are refused."""
	part_select = reference.source.part_select
	if part_select is None:
		return None
	if isinstance(reference, xactflow.ResolvedExternalPortReference):
		instance = None
		resolve = xactflow.parameter_resolver(linked.component.parameters)
		owner = f"component {linked.component.vlnv}"
	else:
		instance = reference.instance.instance_name
		resolve = _resolver(reference.instance)
		owner = f"instance '{instance}'"
	where = (
		f"ad hoc connection '{connection}' takes part of "
		f"{_port_text(instance, reference.port.name, None)}"
	)
	design_resolve = xactflow.parameter_resolver(linked.design.parameters)
	return _part_select_bits(part_select, reference.port, resolve, owner, design_resolve, where)


def _part_select_bits(part_select, port, resolve, owner, range_resolve, where):
	"""The bits of a port that a partSelect selects (step 7d decision 3): None for the whole
	port, or (left, right) in the port's numbering. The port's bounds are worked out with resolve,
	its owner's parameters, and the range's with range_resolve. The range must lie inside the
	port's bounds and run the same way as them, or be one bit; one that covers the whole port is
	the whole port. Indices, a partSelect with no range and one on a port with no vector are
	refused, each message led by where."""
	if part_select.indices:
		raise ValueError(
			f"{where} by indices (partSelect): indices pick array elements, and port arrays are "
			"not supported yet"
		)
	if part_select.range is None:
		raise ValueError(f"{where}, but its partSelect has no range")
	bounds = _port_range(port, resolve, owner)
	if bounds is None:
		raise ValueError(f"{where}, but the port is one bit with no range to select from")
	left, right = _range_bounds(part_select.range, range_resolve, where)
	low, high = sorted(bounds)
	if not (low <= left <= high and low <= right <= high):
		raise ValueError(
			f"{where} [{left}:{right}], outside the port's bounds [{bounds[0]}:{bounds[1]}]"
		)
	if left != right and (left > right) != (bounds[0] > bounds[1]):
		raise ValueError(
			f"{where} [{left}:{right}], which runs against the port's [{bounds[0]}:{bounds[1]}]: "
			"not supported"
		)
	if (left, right) == tuple(bounds):
		return None
	return (left, right)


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


def _range_text(bits):
	"""'[<left>:<right>]', or 'the whole port' for None."""
	return "the whole port" if bits is None else f"[{bits[0]}:{bits[1]}]"


def _overlaps(first, second):
	"""Whether two bit ranges (left, right) share a bit, where None is the whole port."""
	if first is None or second is None:
		return True
	return max(min(first), min(second)) <= min(max(first), max(second))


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


def _ties(linked):
	"""The ports that the tied ad hoc connections tie (steps 7c, 7d, 7e), in design order:
	instance name -> {port name -> {bits -> what they are connected to}}, with bits None for the
	whole port (_selection) and None for bits of a port tied 'open' (an unused wire, step 7d
	decision 6), and top output, or slice of one (_top_slice), -> constant for each assign to
	write. A value or 'default' ties an instance input to a sized constant (_tie_constant), or
	drives a top output, or the bits of it selected, through an assign; a value on any other port
	is refused, as something else drives that port (decision 3). 'open' leaves any port open on
	purpose: an instance port is written as '.<port>()' and a top port is left unconnected
	(decision 4). A tied port is in no other connection (_check_tied_ports, _bus_nets)."""
	ports = {}
	assigns = {}
	top_resolve = xactflow.parameter_resolver(linked.component.parameters)
	for connection in linked.design.ad_hoc_connections:
		if connection.tied_value is None:
			continue
		name = connection.name
		is_open = connection.tied_value.value.strip() == "open"
		for reference in _ad_hoc_references(linked, name):
			_check_reference(name, reference)
			bits = _selection(linked, name, reference)
			instance = reference.instance.instance_name
			where = _port_text(instance, reference.port.name, bits)
			direction = reference.port.wire.direction
			if is_open:
				constant = "" if bits is None else None
			elif direction is not ipxact.Direction.IN:
				kind = "an output" if direction is ipxact.Direction.OUT else "an inout"
				raise ValueError(
					f"ad hoc connection '{name}' ties {where}, {kind}, to a value: only an input "
					"can be tied to one, as an output or inout drives its port itself"
				)
			else:
				constant = _tie_constant(
					linked, connection, reference.port, bits, _resolver(reference.instance),
					f"instance '{instance}'", where,
				)
			ports.setdefault(instance, {}).setdefault(reference.port.name, {})[bits] = constant
		for external in linked.ad_hoc_external_ports.get(name, []):
			_check_external(name, external)
			bits = _selection(linked, name, external)
			if is_open:
				continue
			where = _port_text(None, external.port.name, bits)
			direction = external.port.wire.direction
			if direction is not ipxact.Direction.OUT:
				kind = "an input" if direction is ipxact.Direction.IN else "an inout"
				raise ValueError(
					f"ad hoc connection '{name}' ties {where}, {kind}, to a value: only a top "
					"output can be tied to one, as a top input or inout is driven from outside "
					"the module"
				)
			assigns[_top_slice(external.port.name, bits)] = _tie_constant(
				linked, connection, external.port, bits, top_resolve,
				f"component {linked.component.vlnv}", where,
			)
	return ports, assigns


def _tie_constant(linked, connection, port, bits, resolve, owner, where):
	"""The sized constant a tied connection ties a port, or the bits of it it selects, to (step
	7c decisions 2, 5 and 7, step 7d decision 6): its tiedValue, or for 'default' the port's own
	default value, worked out with resolve, the owner's parameters. The value must work out to a
	whole number from 0 to 2^W - 1 for W bits (SCR 14.1: the port slice's width), and is written
	in hex ('16'hff'), or in binary for one bit ('1'b0'). A fill literal ('0, '1, 'x, 'z), a real
	or negative number, a value too big for the port, and one that can't be worked out are
	refused (_sized_constant): SCR 14.1 makes a tie value an unsigned bit vector."""
	bounds = bits if bits is not None else _port_range(port, resolve, owner)
	width = 1 if bounds is None else abs(bounds[0] - bounds[1]) + 1
	ties = f"ad hoc connection '{connection.name}' ties {where} ({width} bit{'s' * (width > 1)})"
	text = connection.tied_value.value.strip()
	if text == "default":
		text = _default_value(port, ties)  # refuses an output first: it has none (SCR 6.23)
		if bits is not None:
			raise ValueError(
				f"{ties} to its default value ('default'): the default value of part of a port is "
				"not supported yet"
			)
		ties += f" to its default value {text}"
	else:
		ties += f" to {text}"
		resolve = xactflow.parameter_resolver(linked.design.parameters)
	return _sized_constant(text, width, resolve, ties)


def _sized_constant(text, width, resolve, what):
	"""A value, worked out with resolve, as a constant of width bits (step 7c decisions 2 and 7,
	step 7f decision 7): a whole number from 0 to 2^W - 1 (_whole_number), written as _constant
	writes it. A value too big for the port is refused, the message led by what, which says where
	the value is."""
	value = _whole_number(text, resolve, what)
	if value >= 1 << width:
		raise ValueError(f"{what}, which works out to {value}: too big for the port")
	return _constant(value, width)


def _constant(value, width):
	"""value as a constant of width bits: in hex ('16'hff'), or in binary for one bit ('1'b0')."""
	return f"1'b{value}" if width == 1 else f"{width}'h{value:x}"


def _default_value(port, ties):
	"""The default value of a port tied with tiedValue 'default' (step 7c decision 5): the
	defaultValue of its one driver. A port with none is refused (SCR 6.25, and SCR 6.23 for an
	output), and so is a driver rtlgen can't write."""
	ties += " to its default value ('default')"
	if port.wire.direction is ipxact.Direction.OUT:
		raise ValueError(f"{ties}, but an output has no default value (SCR 6.23)")
	drivers = port.wire.drivers
	if not drivers:
		raise ValueError(f"{ties}, but the port has none (SCR 6.25)")
	if len(drivers) > 1:
		raise ValueError(
			f"{ties}, but the port has {len(drivers)} drivers: several are not supported yet"
		)
	driver = drivers[0]
	if driver.default_value is None:
		raise ValueError(
			f"{ties}, but its driver is a clockDriver or singleShotDriver, not a default value "
			"(SCR 6.25)"
		)
	if driver.range is not None or driver.view_refs:
		raise ValueError(
			f"{ties}, but its driver is only for part of the port (range) or for some views "
			"(viewRef): not supported yet"
		)
	return driver.default_value.value.strip()


def _assign_lines(linked):
	"""'  assign <top output> = <constant>;' for each top output tied to a value, in design order,
	then a blank line; nothing when there is none (step 7c decision 3). Then the same for each top
	output that takes its logical port's default through a hierInterface (step 8c, _hier_wiring),
	and '  assign <net> = <bus net>;' for each net that an output shares with a bus net it is
	connected to (step 9c, _bus_wiring)."""
	_, assigns = _ties(linked)
	_, defaults = _hier_wiring(linked)
	_, _, shared = _bus_wiring(linked)
	assigns = {**assigns, **defaults, **shared}
	lines = "".join(f"  assign {port} = {constant};\n" for port, constant in assigns.items())
	return lines + "\n" if lines else ""


def _bus_nets(linked):
	"""The bus nets and what instance ports they reach, as _bus_wiring gives them."""
	groups, ports, _ = _bus_wiring(linked)
	return groups, ports


def _bus_wiring(linked):
	"""The bus nets (steps 6, 7f, 7g): for each interconnection in design order, (its name,
	[(net name, width), ...]), and instance name -> {port name -> {bits -> expression}}, with
	bits None for the whole port or the (left, right) a port map's partSelect selects, and the
	expression a net, a slice of one, or the constant of a default. Each logical port that both
	ends map is one net, named <interconnection>_<logical port>, in the first end's port-map
	order (D18), numbered like the logical port and covering every logical bit either end maps
	(step 7g decision 1): each port map is connected to the net's slice of the logical bits it
	carries (_net_slice). A logical port that only one end maps makes no net: its input may take
	the abstraction definition's default value (step 7f, _one_end_default). The checks are D19's
	(_check_bus_bits, _add_bus_piece); what rtlgen can't wire yet is refused here and in
	_check_interconnection, _check_port_maps and _port_map_pieces (D20). Also, for an output
	that other nets share (step 9c, _add_net_piece), net -> what drives it, for each assign to
	write."""
	groups = []
	ports = {}
	owners = {}
	shared = ({}, {}, _ad_hoc_drivers(linked))
	ad_hoc, ad_hoc_ports = _ad_hoc_nets(linked)
	model = linked.component.model or ipxact.Model()
	taken = {
		port.name: f"top port '{port.name}'" for port in model.ports
		if port.wire is None or port.wire.direction is not ipxact.Direction.PHANTOM
	}
	taken.update({name: f"instance '{name}'" for name in linked.instances})
	taken.update({name: f"ad hoc net '{name}'" for name, width in ad_hoc})
	ad_hoc_bits = _ad_hoc_bits(linked)
	tied = _tied_connections(linked)
	for monitor in linked.monitor_interconnections:
		raise ValueError(
			f"monitor interconnection '{monitor.name}' in design {linked.vlnv}: "
			"monitor interconnections are not supported yet"
		)
	names = set()
	for interconnection in linked.interconnections:
		if interconnection.name in names:
			raise ValueError(
				f"design {linked.vlnv} has two interconnections named '{interconnection.name}': "
				"names must be unique"
			)
		names.add(interconnection.name)
		_check_interconnection(linked, interconnection)
		if interconnection.hier_interfaces:  # wired below, by _hier_wiring (step 8c)
			continue
		first, second = interconnection.endpoints
		first_pieces = _end_pieces(interconnection, first)
		second_pieces = _end_pieces(interconnection, second)
		ends = ((first, first_pieces, second_pieces), (second, second_pieces, first_pieces))
		for end, own, other in ends:
			for logical, pieces in own.items():
				if logical in other:
					continue
				for piece in pieces:
					default = _one_end_default(
						linked, interconnection, end, logical, piece, ad_hoc_bits
					)
					if default is not None:
						what = (
							f"the default of logical port '{logical}' in interconnection "
							f"'{interconnection.name}'"
						)
						_add_bus_piece(ports, owners, ad_hoc_bits, tied, end, piece, default, what)
		nets = []
		for logical in first_pieces:
			if logical not in second_pieces:
				continue
			net = f"{interconnection.name}_{logical}"
			what = f"bus net '{net}' of interconnection '{interconnection.name}'"
			_check_name(net, what)
			if net in taken:
				raise ValueError(
					f"{what} has the same name as {taken[net]}: they would clash in the module"
				)
			taken[net] = what
			sides = ((first, first_pieces[logical]), (second, second_pieces[logical]))
			_check_bus_bits(net, sides)
			high = max(carried[0] for end, pieces in sides for port, bits, carried in pieces)
			nets.append((net, high + 1))
			for end, pieces in sides:
				for piece in pieces:
					expression = _net_slice(net, piece[2], high)
					_add_net_piece(
						ports, owners, ad_hoc_bits, ad_hoc_ports, tied, shared, end, piece, net,
						expression, what,
					)
		groups.append((interconnection.name, nets))
	connections, _ = _hier_wiring(linked)
	for end, piece, expression, what in connections:
		_add_bus_piece(ports, owners, ad_hoc_bits, tied, end, piece, expression, what)
	_, assigns, _ = shared
	return groups, ports, assigns


def _add_net_piece(
	ports, owners, ad_hoc_bits, ad_hoc_ports, tied, shared, end, piece, net, expression, what
):
	"""Connect a piece of an instance port to its slice of bus net net, expression, as
	_add_bus_piece does, but for an output that other nets share (step 9c): the output is
	connected to the first bus net it is on, in design order, and every other net it is on is
	driven from that one by an assign, in shared (decision 1). Another bus net takes the whole
	of the first one, for the same bits of the port, which must be the whole of both nets
	(decision 2). An ad hoc net takes the bits of the bus net that its connection takes of the
	port, and must have no other driver (decision 3, SCR 6.9). Those bits lie inside the bus
	piece, which the port's connection writes, as _port_connections places bus pieces after ad
	hoc ones. Refused: an output that is only part of a net it shares. An input or an
	inout is placed as before, so one on several nets is refused in _add_bus_piece, as are other
	overlaps."""
	homes, assigns, drivers = shared
	instance = end.instance.instance_name
	port, bits, carried = piece
	if port.wire.direction is not ipxact.Direction.OUT:
		_add_bus_piece(ports, owners, ad_hoc_bits, tied, end, piece, expression, what)
		return
	where = _port_text(instance, port.name, bits)
	verb = "is" if bits is None else "are"
	home = homes.get((instance, port.name, bits))
	if home is not None:
		home_net, home_expression = home
		nets = f"bus nets '{home_net}' and '{net}'"
		for shared_net, shared_expression in ((home_net, home_expression), (net, expression)):
			if shared_expression != shared_net:
				raise ValueError(
					f"{where} {verb} on {nets}, but only part of '{shared_net}' "
					f"({shared_expression}): an output on several nets is supported only as the "
					"whole of each, for now"
				)
		assigns[net] = home_net
		return
	others = []
	for other, connection in ad_hoc_bits.get((instance, port.name), []):
		if connection in tied or not _within(other, bits):
			others.append((other, connection))
			continue
		nets = f"bus net '{net}' and in ad hoc connection '{connection}'"
		if expression != net:
			raise ValueError(
				f"{where} {verb} on {nets}, but only part of '{net}' ({expression}): an output "
				"that an ad hoc connection also takes is supported only as the whole of its bus "
				"net, for now"
			)
		ad_hoc_net = ad_hoc_ports[instance][port.name][other]
		for driver in drivers.get(connection, []):
			if driver != (instance, port.name, other):
				raise ValueError(
					f"{where} {verb} on {nets}, whose net '{ad_hoc_net}' {_port_text(*driver)} "
					"also drives: it would have two drivers (SCR 6.9)"
				)
		bounds = bits or _port_range(port, _resolver(end.instance), f"instance '{instance}'")
		bounds = bounds or (0, 0)
		logical = _logical_slice(bounds, carried, other or bounds)
		assigns[ad_hoc_net] = _net_slice(net, logical, carried[0])
	_add_bus_piece(
		ports, owners, {(instance, port.name): others}, tied, end, piece, expression, what
	)
	homes[(instance, port.name, bits)] = (net, expression)


def _within(inner, outer):
	"""Whether the bits inner (left, right) lie inside outer, where None is the whole port."""
	if outer is None:
		return True
	if inner is None:
		return False
	return min(outer) <= min(inner) and max(inner) <= max(outer)


def _logical_slice(bounds, carried, physical):
	"""The logical bits (left, right) that the physical bits physical carry, of a port map whose
	physical bits bounds carry the logical bits carried, left to left: the inverse of
	_physical_bits."""
	step = -1 if bounds[0] > bounds[1] else 1
	left = carried[0] - (physical[0] - bounds[0]) * step
	return (left, left - abs(physical[0] - physical[1]))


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


def _hier_wiring(linked):
	"""The wiring of each interconnection that reaches a bus interface of the top through a
	hierInterface (step 8c): [(end, piece, expression, what)] for the instance's pieces, each
	connected straight to the slice of a top port that carries the same logical bits (decision 1,
	IEEE 1685-2022 6.5.5.2), and top port slice -> constant for each top output that takes its
	logical port's default (decision 3). The rules between the two sides are those between two
	instances (decision 3): an instance output on a top input, and an instance input on a top
	output, are refused; a logical port only the instance maps follows step 7f
	(_one_end_default), and its input bits that the top does not map are refused where the port
	is written (_port_expression); a logical port only the top maps leaves a top input unused and
	gives a top output its default (_top_default); top output bits that only the top maps are
	refused. Top port bits that an ad hoc connection or another interconnection also reaches are
	refused (decision 4)."""
	connections = []
	assigns = {}
	ad_hoc_bits = _ad_hoc_bits(linked)
	top_resolve = xactflow.parameter_resolver(linked.component.parameters)
	owner = f"component {linked.component.vlnv}"
	reached = {}  # top port name -> [(bits, what reaches them)]
	for connection in _ad_hoc_names(linked):
		for instance, port, bits in _ad_hoc_keys(linked, connection):
			if instance is None:
				reached.setdefault(port, []).append((bits, f"ad hoc connection '{connection}'"))
	for interconnection in linked.interconnections:
		if not interconnection.hier_interfaces:
			continue
		_check_interconnection(linked, interconnection)
		end = interconnection.endpoints[0]
		instance = end.instance.instance_name
		resolve = _resolver(end.instance)
		who = f"interconnection '{interconnection.name}'"
		own = _end_pieces(interconnection, end)
		boundary = _top_pieces(linked, interconnection)
		for top_pieces in boundary.values():
			for top_port, top_bits, top_carried in top_pieces:
				for other, by in reached.get(top_port.name, []):
					if _overlaps(top_bits, other):
						where = _port_text(None, top_port.name, top_bits)
						verb = "is" if top_bits is None else "are"
						raise ValueError(
							f"{where} {verb} reached through {who} and by {by}: a port bit can't "
							"be on both"
						)
				reached.setdefault(top_port.name, []).append((top_bits, who))
		for logical, pieces in own.items():
			if logical in boundary:
				continue
			for piece in pieces:
				default = _one_end_default(
					linked, interconnection, end, logical, piece, ad_hoc_bits
				)
				if default is not None:
					what = f"the default of logical port '{logical}' in {who}"
					connections.append((end, piece, default, what))
		for logical, top_pieces in boundary.items():
			pieces = own.get(logical)
			if pieces is None:
				for top_piece in top_pieces:
					constant = _top_default(linked, interconnection, logical, top_piece)
					if constant is not None:
						assigns[_top_slice(top_piece[0].name, top_piece[1])] = constant
				continue
			covered = set()
			for port, bits, carried in pieces:
				whole = _port_range(port, resolve, f"instance '{instance}'")
				bounds = bits or whole or (0, 0)
				for top_port, top_bits, top_carried in top_pieces:
					high, low = min(carried[0], top_carried[0]), max(carried[1], top_carried[1])
					if high < low:
						continue
					directions = (port.wire.direction, top_port.wire.direction)
					if directions == (ipxact.Direction.OUT, ipxact.Direction.IN):
						raise ValueError(
							f"{who} drives top input '{top_port.name}' from output "
							f"'{port.name}' of instance '{instance}': the input is driven from "
							"outside the module"
						)
					if directions == (ipxact.Direction.IN, ipxact.Direction.OUT):
						raise ValueError(
							f"{who} joins top output '{top_port.name}' to input '{port.name}' of "
							f"instance '{instance}', so nothing drives the output"
						)
					covered.update(range(low, high + 1))
					sub = _physical_bits(bounds, carried, (high, low))
					top_whole = _port_range(top_port, top_resolve, owner)
					top_bounds = top_bits or top_whole or (0, 0)
					top_sub = _physical_bits(top_bounds, top_carried, (high, low))
					key = None if whole is None or sub == tuple(whole) else sub
					whole_top = top_whole is None or top_sub == tuple(top_whole)
					expression = _top_slice(top_port.name, None if whole_top else top_sub)
					what = f"top port slice '{expression}' of {who}"
					connections.append((end, (port, key, (high, low)), expression, what))
			for top_port, top_bits, top_carried in top_pieces:
				alone = set(range(top_carried[1], top_carried[0] + 1)) - covered
				if alone and top_port.wire.direction is ipxact.Direction.OUT:
					runs = ", ".join(_range_text(run) for run in _bit_runs(alone))
					where = _port_text(None, top_port.name, top_bits)
					raise ValueError(
						f"{where}, a top output, carries logical bits {runs} of '{logical}' in "
						f"{who}, which only the top's bus interface maps, so nothing drives them"
					)
	return connections, assigns


def _physical_bits(bounds, carried, logical):
	"""The physical bits (left, right) that carry the logical bits logical of a port map whose
	physical bits bounds carry the logical bits carried, left to left (IEEE 1685-2022 6.5.5.1
	b)."""
	step = -1 if bounds[0] > bounds[1] else 1
	left = bounds[0] + step * (carried[0] - logical[0])
	return (left, left + step * (logical[0] - logical[1]))


def _top_default(linked, interconnection, logical, piece):
	"""For a logical port that only the top's bus interface maps in a hierarchical connection
	(step 8c decision 3), the constant that drives a top output, or the bits of it the port map
	selects: the logical bits they carry of the logical port's default value (7.5.5 Rule A, as
	_one_end_default
	does for an instance input). None for a top input or inout, which is left unused. Refused: a
	top output whose logical port has no default, as nothing drives it, and a logical port with
	match (SCR 6.33)."""
	top = interconnection.hier_interfaces[0].bus_interface
	pin, bits, _ = piece
	where = (
		f"interconnection '{interconnection.name}': logical port '{logical}' is mapped only by "
		f"bus interface '{top.name}' of the top"
	)
	reference, definition, port = _abstraction_port(linked, top, logical, where)
	if pin.wire.direction is not ipxact.Direction.OUT:
		return None
	if port.wire.default_value is None:
		raise ValueError(
			f"{where}, so nothing drives its top output '{pin.name}': the abstraction definition "
			"gives it no default"
		)
	resolve = xactflow.parameter_resolver(linked.component.parameters)
	owner = f"component {linked.component.vlnv}"
	return _default_constant(
		where, reference, definition, port, piece, top.mode, resolve, owner, "top output"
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


def _net_slice(net, carried, high):
	"""How the logical bits (left, right) a port map carries are written on its bus net, which
	is numbered [high:0] (step 7g decisions 1 and 5): the net when they are all of it,
	'<net>[<bit>]' for one bit, else '<net>[<left>:<right>]'."""
	if carried == (high, 0):
		return net
	if carried[0] == carried[1]:
		return f"{net}[{carried[0]}]"
	return f"{net}[{carried[0]}:{carried[1]}]"


def _check_bus_bits(net, sides):
	"""Refuse what a bus net can't carry, from its two sides as (end, pieces) (D19 item 3, by
	logical bits since step 7g): two inputs or two outputs on the same logical bits
	(_check_bus_directions), and an input whose logical bits only its own end maps, which
	nothing drives (step 7g decision 2). An output's or inout's bits that only its own end maps
	are driven and not read."""
	(first, first_pieces), (second, second_pieces) = sides
	for first_port, first_bits, first_carried in first_pieces:
		for second_port, second_bits, second_carried in second_pieces:
			if _overlaps(first_carried, second_carried):
				_check_bus_directions(net, [(first, first_port.name), (second, second_port.name)])
	for (end, pieces), (_, other) in (sides, sides[::-1]):
		reached = set()
		for port, bits, (left, right) in other:
			reached.update(range(right, left + 1))
		for port, bits, (left, right) in pieces:
			alone = set(range(right, left + 1)) - reached
			if alone and port.wire.direction is ipxact.Direction.IN:
				runs = ", ".join(_range_text(run) for run in _bit_runs(alone))
				raise ValueError(
					f"{_port_text(end.instance.instance_name, port.name, bits)}, an input, "
					f"carries logical bits {runs} of bus net '{net}', which only its own end maps, "
					"so nothing drives them: map them at the other end too, or narrow the "
					"logical range"
				)


def _bit_runs(bits):
	"""Bit numbers as runs (high, low) of consecutive bits, from the highest."""
	runs = []
	for bit in sorted(bits, reverse=True):
		if runs and runs[-1][1] == bit + 1:
			runs[-1] = (runs[-1][0], bit)
		else:
			runs.append((bit, bit))
	return runs


def _add_bus_piece(ports, owners, ad_hoc_bits, tied, end, piece, expression, what):
	"""Connect the bits of an instance port that a port map maps, piece (port, bits, logical
	bits), to expression, which what names, in ports (_bus_nets), with owners keeping what each
	is. Bits that an ad hoc connection or another bus piece also reaches are refused (D19 item 5
	and step 7c decision 6, by bits since step 7g decision 3): a port bit takes one expression."""
	instance = end.instance.instance_name
	port, bits, _ = piece
	where = _port_text(instance, port.name, bits)
	verb = "is" if bits is None else "are"
	for other, connection in ad_hoc_bits.get((instance, port.name), []):
		if _overlaps(bits, other):
			if connection in tied:
				raise ValueError(
					f"{where} {verb} on {what} and {verb} tied by ad hoc connection "
					f"'{connection}': a tied port can't be in another connection"
				)
			raise ValueError(
				f"{where} {verb} on {what} and in ad hoc connection '{connection}': a port bit "
				"can't be on both"
			)
	placed = ports.setdefault(instance, {}).setdefault(port.name, {})
	for other in placed:
		if _overlaps(bits, other):
			raise ValueError(
				f"{where} {verb} on {what}, and {_port_text(instance, port.name, other)} on "
				f"{owners[(instance, port.name, other)]}: a port bit can't be on both"
			)
	placed[bits] = expression
	owners[(instance, port.name, bits)] = what


def _one_end_default(linked, interconnection, end, logical, piece, ad_hoc_bits):
	"""What the physical port of a logical port that only one end of an interconnection maps is
	connected to (step 7f): for an input, the default value of the logical port in its
	abstraction definition (IEEE 1685-2022 7.5.5 Rule A), as a sized constant (decisions 2 and
	7, _sized_constant); None for a port left to the other connections, which is an output or
	an inout (written open, decision 3) or an input whose logical port has no default (an open
	input, refused unless an ad hoc connection reaches it, decision 4). Refused: a logical port
	with match, which both ends must map (SCR 6.33, decision 6), an input with a default that an
	ad hoc connection also reaches (decision 5), and an abstractionRef that sets parameter
	values of the abstraction definition (decision 7). piece is (port, bits, logical bits), as
	_port_map_pieces gives it: since step 7g the default may fill a slice of the port, and it
	takes the logical bits the port map carries of the default (_default_constant)."""
	instance = end.instance.instance_name
	pin, bits, _ = piece
	physical = pin.name
	where = (
		f"interconnection '{interconnection.name}': logical port '{logical}' is mapped only by bus "
		f"interface '{end.bus_interface.name}' of instance '{instance}'"
	)
	reference, definition, port = _abstraction_port(linked, end.bus_interface, logical, where)
	if pin.wire.direction is not ipxact.Direction.IN or port.wire.default_value is None:
		return None
	for other, connection in ad_hoc_bits.get((instance, physical), []):
		if _overlaps(bits, other):
			raise ValueError(
				f"{where}, so its input '{physical}' takes the abstraction definition's default "
				f"value, and it is also in ad hoc connection '{connection}': a port can't take both"
			)
	return _default_constant(
		where, reference, definition, port, piece, end.bus_interface.mode,
		_resolver(end.instance), f"instance '{instance}'", "input",
	)


def _abstraction_port(linked, bus_interface, logical, where):
	"""The abstractionRef of a bus interface, the abstraction definition it names, and that
	definition's wire port for a logical port that only one side maps (step 7f), with where
	leading the messages. Refused: a definition that is not in the library, a logical port that is
	not a wire port in it, and one with match, which both sides must map (SCR 6.33)."""
	reference = bus_interface.abstraction_types[0].abstraction_ref
	definition = linked.library.get_abstraction_definition(reference.vlnv)
	if definition is None:
		raise ValueError(
			f"{where}, and its abstraction definition {reference.vlnv} is not in the library "
			"(SCR 1.2)"
		)
	# A logical port that the definition does not define is SCR 6.1's, which XactFlow checks (D42).
	port = next(p for p in definition.ports if p.logical_name == logical)
	if port.wire is None:
		raise ValueError(
			f"{where}, and abstraction definition {definition.vlnv} defines '{logical}' as a "
			"transactional port, not a wire port (SCR 6.13)"
		)
	if port.match:
		raise ValueError(
			f"{where}, but abstraction definition {definition.vlnv} sets match on it, so both ends "
			"must map it (SCR 6.33)"
		)
	return reference, definition, port


def _default_constant(where, reference, definition, port, piece, mode, resolve, owner, kind):
	"""The default value of a logical port, the abstraction definition port port, for the bits
	of a port that a port map fills, piece (pin, bits, logical bits) as _port_map_pieces gives
	it, pin a port of owner worked out with resolve: the logical bits the port map carries of the
	default, as a constant of their width (step 7f decision 7, _constant). Bit i of the default
	is logical bit i (fix of the default slices, 2026-12-02, decision 1). The default is a whole
	number (_whole_number) that must fit the logical port's width for an interface of mode, when
	the abstraction definition gives one, and may be any size when it gives none (decision 2,
	_logical_width). An abstractionRef that sets parameter values of the definition is
	refused."""
	if reference.config_element_values:
		raise ValueError(
			f"{where}, whose abstractionRef sets parameter values of abstraction definition "
			f"{definition.vlnv} (configurableElementValues): not supported yet"
		)
	pin, bits, carried = piece
	bounds = bits if bits is not None else _port_range(pin, resolve, owner)
	width = 1 if bounds is None else abs(bounds[0] - bounds[1]) + 1
	text = port.wire.default_value.value.strip()
	what = (
		f"{where}, so its {kind} '{pin.name}' ({width} bit{'s' * (width > 1)}) takes the "
		f"abstraction definition's default value {text}"
	)
	parameters = xactflow.parameter_resolver(definition.parameters)
	value = _whole_number(text, parameters, what)
	logical_width = _logical_width(port, mode, parameters, where)
	if logical_width is not None and value >= 1 << logical_width:
		raise ValueError(
			f"{what}, which works out to {value}: too big for logical port '{port.logical_name}' "
			f"({logical_width} bit{'s' * (logical_width > 1)})"
		)
	return _constant(value >> carried[1] & ((1 << width) - 1), width)


def _logical_width(port, mode, resolve, where):
	"""The width that the abstraction definition gives logical port port for an interface of
	mode, an initiator or a target, worked out with resolve; None when it gives none, as the
	logical port then has no upper bound (6.5.5). A width that is not a whole number of 1 or more
	is refused."""
	constraints = {
		ipxact.InterfaceMode.INITIATOR: port.wire.on_initiator,
		ipxact.InterfaceMode.TARGET: port.wire.on_target,
	}.get(mode)
	if constraints is None or constraints.width is None:
		return None
	text = constraints.width.value.strip()
	what = f"{where}, and the width of logical port '{port.logical_name}' is {text}"
	try:
		width = xactflow.evaluate(text, resolve)
	except xactflow.ExpressionError as error:
		raise ValueError(f"{what}, which cannot be worked out: {error}") from error
	if not isinstance(width, int) or width < 1:
		raise ValueError(f"{what}: a width is a whole number of 1 or more")
	return width


def _check_bus_directions(net, sides):
	"""Refuse a bus net that nothing drives or that two outputs drive (D19 item 3). An inout on
	either side is accepted."""
	directions = []
	for end, name in sides:
		port = next(p for p in end.instance.component.model.ports if p.name == name)
		directions.append((f"{end.instance.instance_name}.{name}", port.wire.direction))
	listed = ", ".join(f"{where} ({direction.value})" for where, direction in directions)
	kinds = {direction for where, direction in directions}
	if kinds == {ipxact.Direction.IN}:
		raise ValueError(f"bus net '{net}' joins two inputs ({listed}): nothing drives it")
	if kinds == {ipxact.Direction.OUT}:
		raise ValueError(f"bus net '{net}' joins two outputs ({listed}): both drive it")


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


def _check_reference(connection, reference):
	"""Refuse a port reference that rtlgen can't write yet."""
	_check_name(
		reference.port.name,
		f"port name '{reference.port.name}' of instance '{reference.instance.instance_name}'"
	)
	if reference.port.wire is None:
		raise ValueError(
			f"ad hoc connection '{connection}' connects port '{reference.port.name}' "
			f"of instance '{reference.instance.instance_name}', which is "
			"not a wire port: transactional ports are not supported yet"
		)
	if reference.port.wire.direction is ipxact.Direction.PHANTOM:
		raise ValueError(
			f"ad hoc connection '{connection}' connects port '{reference.port.name}' "
			f"of instance '{reference.instance.instance_name}', which is "
			"phantom: it is not in the module"
		)
	if reference.port.arrays:
		raise ValueError(
			f"ad hoc connection '{connection}' connects port '{reference.port.name}' "
			f"of instance '{reference.instance.instance_name}', which is "
			"an array: port arrays are not supported yet"
		)
	if reference.source.sub_port_refs:
		raise ValueError(
			f"ad hoc connection '{connection}' connects a sub-port of port '{reference.port.name}' "
			f"of instance '{reference.instance.instance_name}' (subPortReference): "
			"sub-ports of structured ports are not supported yet"
		)


def _check_external(connection, external):
	"""Refuse a top-port reference that rtlgen can't write yet (decisions 10 and 11). A
	partSelect is checked in _selection (step 7e)."""
	where = f"ad hoc connection '{connection}' connects top port '{external.port.name}'"
	if external.port.wire is None:
		raise ValueError(
			f"{where}, which is not a wire port: transactional ports are not supported yet"
		)
	if external.port.wire.direction is ipxact.Direction.PHANTOM:
		raise ValueError(f"{where}, which is phantom: it is not in the module")
	if external.source.sub_port_refs:
		raise ValueError(
			f"{where} through a subPortReference: sub-ports of structured ports are not "
			"supported yet"
		)


def _structured_connections(linked):
	"""The ad hoc connections that reach a structured port (step 9b, structured nets): instance
	name -> {port name -> the net or top port it is connected to}, the names of the top ports
	they reach, and the (net name, type) of each net to declare, in design order. Connections that
	share a structured port are one net (structured nets decision 3, as D9 item 2), with one
	driver, an instance output or a top input, and any number of readers, instance inputs or a
	top output (decision 1): a net with no driver is refused here, one with two is SCR 6.9's,
	which XactFlow checks (D42). Every packed port on a net has the same type and packed
	dimensions (step 9b decision 3, _structured_type); XactFlow compares unpacked ones (SCR 6.50,
	unpacked structs decision 1). A net that reaches a top port is that port (step 9b
	decision 2, as D15); any other is declared with its driver's type, as _wire_line writes it,
	and named after its first connection in design order. Refused, naming the connection: a tie,
	a part select, a sub-port, a wire port in the connection, an array port; and for a net: two
	top ports, no driver, different types, and a name that is not an identifier or is a top
	port's or an instance's."""
	model = linked.component.model or ipxact.Model()
	top_names = {
		port.name for port in model.ports
		if port.wire is None or port.wire.direction is not ipxact.Direction.PHANTOM
	}
	top_resolve = xactflow.parameter_resolver(linked.component.parameters)
	ends = {}  # connection name -> [(instance name, or None for a top port, its end)]
	for connection in linked.design.ad_hoc_connections:
		name = connection.name
		if not _is_structured(linked, name):
			continue
		label = f"ad hoc connection '{name}'"
		references = _ad_hoc_references(linked, name)
		externals = linked.ad_hoc_external_ports.get(name, [])
		connection_ends = (
			[(r.instance.instance_name, r) for r in references] + [(None, e) for e in externals]
		)
		if connection.tied_value is not None:
			instance, end = next((i, e) for i, e in connection_ends if e.port.structured is not None)
			raise ValueError(
				f"{label} ties {_port_text(instance, end.port.name, None)}, a structured port: "
				"ties on structured ports are not supported yet, as rtlgen can't size a constant "
				"for a type it doesn't know"
			)
		for instance, end in connection_ends:
			where = _port_text(instance, end.port.name, None)
			if end.port.structured is None:
				raise ValueError(
					f"{label} joins a structured port with {where}, which is not one: rtlgen can't "
					"count a structured port's bits, so it can't check the widths"
				)
			if instance is not None:
				_check_name(end.port.name, f"port name '{end.port.name}' of instance '{instance}'")
			if end.port.arrays:
				raise ValueError(
					f"{label} connects {where}, which is an array: port arrays are not supported "
					"yet"
				)
			if end.source.part_select is not None:
				raise ValueError(
					f"{label} takes part of {where}, a structured port: only whole structured "
					"ports are supported yet"
				)
			if end.source.sub_port_refs:
				raise ValueError(
					f"{label} connects a sub-port of {where} (subPortReference): sub-ports of "
					"structured ports are not supported yet"
				)
		ends[name] = connection_ends
	# Connections that share a port are one net (decision 3).
	parent = {name: name for name in ends}

	def root(name):
		while parent[name] != name:
			name = parent[name]
		return name

	first = {}  # (instance name or None, port name) -> the first connection that has it
	for name, connection_ends in ends.items():
		for instance, end in connection_ends:
			key = (instance, end.port.name)
			if key in first:
				parent[root(name)] = root(first[key])
			else:
				first[key] = name
	groups = {}
	for name in ends:
		groups.setdefault(root(name), []).append(name)
	ports = {}
	reached = set()
	nets = []
	for group in groups.values():
		if len(group) == 1:
			label = f"ad hoc connection '{group[0]}'"
		else:
			label = (
				"ad hoc connections " + ", ".join(f"'{m}'" for m in group)
				+ " (one net: they share a port)"
			)
		on_net = {}  # (instance name or None, port name) -> (instance name, end), once each
		for name in group:
			for instance, end in ends[name]:
				on_net.setdefault((instance, end.port.name), (instance, end))
		shapes = []
		for instance, end in on_net.values():
			where = _port_text(instance, end.port.name, None)
			if instance is None:
				written, shape = _structured_type(
					end.port, f"{where} of component {linked.component.vlnv}", top_resolve
				)
			else:
				written, shape = _structured_type(end.port, where, _resolver(end.instance))
			shapes.append((instance, end, where, written, shape))
		_, _, first_where, first_written, first_shape = shapes[0]
		for _, _, where, written, shape in shapes[1:]:
			# None is an unpacked struct: XactFlow compares it (SCR 6.50), and refuses a mix.
			if None not in (first_shape, shape) and shape != first_shape:
				raise ValueError(
					f"{label} joins {first_where} ({first_written}) with {where} ({written}): "
					"structured ports join only with the same type and the same packed "
					"dimensions, one-element ones aside, as rtlgen can't count a type's bits"
				)
		tops = [end.port.name for instance, end, *_ in shapes if instance is None]
		if len(tops) > 1:
			raise ValueError(
				f"the net of {label} joins top ports " + ", ".join(f"'{t}'" for t in tops)
				+ ": a net between top ports is not supported yet"
			)
		outputs = [
			(f"{instance}.{end.port.name}", written) for instance, end, _, written, _ in shapes
			if instance is not None and end.port.structured.direction is ipxact.Direction.OUT
		]
		inputs = [
			f"{instance}.{end.port.name}" for instance, end, *_ in shapes
			if instance is not None and end.port.structured.direction is ipxact.Direction.IN
		]
		top = next((end.port for instance, end, *_ in shapes if instance is None), None)
		if top is not None and top.structured.direction is ipxact.Direction.OUT and not outputs:
			raise ValueError(
				f"{label} reaches top output '{top.name}', but no output drives it: "
				f"{', '.join(inputs)} {'is an input' if len(inputs) == 1 else 'are inputs'}"
			)
		if top is None and not outputs:
			raise ValueError(
				f"the net of {label} has no driver: {', '.join(inputs)} "
				f"{'is an input' if len(inputs) == 1 else 'are all inputs'}, and one output must "
				"drive it"
			)
		if top is not None:
			net = top.name
			reached.add(net)
		else:
			net = group[0]
			_check_name(net, f"ad hoc connection name '{net}' in design {linked.vlnv}")
			if net in top_names:
				raise ValueError(
					f"ad hoc connection '{net}' has the same name as a top port: "
					"its net and the port would clash in the module"
				)
			if net in linked.instances:
				raise ValueError(
					f"ad hoc connection '{net}' has the same name as an instance: its net and the "
					"instance would clash in the module"
				)
			nets.append((net, outputs[0][1]))
		for instance, end, *_ in shapes:
			if instance is not None:
				ports.setdefault(instance, {})[end.port.name] = net
	return ports, reached, nets
