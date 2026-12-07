"""The ports an ad hoc connection references, the bits it selects of each, and the checks
on them (D23, D24)."""

import ipxact
import xactflow

from .helpers import _check_name, _part_select_bits, _port_text, _resolver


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
