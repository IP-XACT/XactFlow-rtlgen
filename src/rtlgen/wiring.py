"""What each instance port is connected to, and the module's assigns: brings together the
ad hoc nets, the ties and the bus nets."""

import ipxact

from .helpers import _port_range, _port_text, _resolver, _runs
from .ties import _ties
from .ad_hoc import _ad_hoc_nets
from .bus import _bus_nets, _bus_wiring, _hier_wiring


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
