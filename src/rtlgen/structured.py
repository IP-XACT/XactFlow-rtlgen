"""Nets of structured ports, between instances and to the top's ports (D32, D41, D43)."""

import ipxact
import xactflow

from .helpers import _check_name, _port_text, _resolver, _structured_type
from .references import _ad_hoc_references, _is_structured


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
