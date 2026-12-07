"""Ports tied to a constant or to their default value (D22)."""

import ipxact
import xactflow

from .helpers import _constant, _port_range, _port_text, _resolver, _top_slice, _whole_number
from .references import _ad_hoc_references, _check_external, _check_reference, _selection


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
