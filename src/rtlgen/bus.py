"""Bus nets, the defaults of logical ports that one end maps, the top's bus interfaces and
outputs on several nets (D18, D19, D25, D30, D33, D36)."""

import ipxact
import xactflow

from .helpers import (
	_bit_runs,
	_check_name,
	_constant,
	_overlaps,
	_port_range,
	_port_text,
	_range_text,
	_resolver,
	_top_slice,
	_whole_number,
)
from .port_maps import _check_interconnection, _end_pieces, _top_pieces
from .ad_hoc import (
	_ad_hoc_bits,
	_ad_hoc_drivers,
	_ad_hoc_keys,
	_ad_hoc_names,
	_ad_hoc_nets,
	_tied_connections,
)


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
