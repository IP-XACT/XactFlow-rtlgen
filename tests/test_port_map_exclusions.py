"""Step 7h: informative port maps and excluded ports, which connect nothing at their end: the
logical port then counts as mapped by the other end only (step 7f). The cases change PSLVERR in
bus_to_uart, where bus.m0_pslverr_i (an input) and uart.pslverr_o (an output) map it."""
import dataclasses
import re

import ipxact
import pytest

from rtlgen import _bus_nets, _instance_lines

ENDS = {"bus": 0, "uart": 1}


def _end(linked, instance):
	interconnection = next(i for i in linked.interconnections if i.name == "bus_to_uart")
	return interconnection.endpoints[ENDS[instance]]


def _pslverr_map(linked, instance):
	port_maps = _end(linked, instance).bus_interface.abstraction_types[0].port_maps
	return next(m for m in port_maps if m.logical_port == "PSLVERR")


def _pslverr(linked):
	"""PSLVERR in the APB abstraction definition."""
	reference = _end(linked, "bus").bus_interface.abstraction_types[0].abstraction_ref
	definition = linked.library.get_abstraction_definition(reference.vlnv)
	return next(p for p in definition.ports if p.logical_name == "PSLVERR")


def _tie_bus_pslverr(linked):
	"""Add an ad hoc connection 'tie' that ties bus.m0_pslverr_i to 1."""
	linked.design.ad_hoc_connections.append(
		ipxact.AdHocConnection(name="tie", tied_value=ipxact.Expression(value="1"))
	)
	template = linked.ad_hoc_connections["uart_irq_o_to_cpu_irq_i"][0]
	ports = linked.instances["bus"].component.model.ports
	port = next(p for p in ports if p.name == "m0_pslverr_i")
	linked.ad_hoc_connections["tie"] = [
		dataclasses.replace(template, instance=linked.instances["bus"], port=port)
	]


def test_informative_port_map_connects_nothing(linked):  # IEEE 1685-2022 6.7.3.2 d
	_pslverr_map(linked, "uart").is_informative = True
	_pslverr(linked).wire.default_value = ipxact.Expression(value="0")  # for bus's input: 7f
	groups, _ = _bus_nets(linked)
	assert "bus_to_uart_PSLVERR" not in dict(groups[2][1])
	lines = _instance_lines(linked)
	assert "    .m0_pslverr_i(1'b0),\n" in lines and "    .pslverr_o(),\n" in lines


def test_excluded_port_connects_nothing(linked):  # 7.4.2
	_end(linked, "bus").source.exclude_ports = [ipxact.TextValue(value="m0_pslverr_i")]
	_tie_bus_pslverr(linked)  # now an open input (step 7a): tied ad hoc
	lines = _instance_lines(linked)
	assert "    .m0_pslverr_i(1'b1),\n" in lines and "    .pslverr_o(),\n" in lines


def test_port_map_left_out_is_not_checked(linked):  # it connects nothing
	port_map = _pslverr_map(linked, "uart")
	port_map.is_informative = True
	port_map.invert = True  # refused on a port map that connects (D20 item 4)
	_pslverr(linked).wire.default_value = ipxact.Expression(value="0")
	_bus_nets(linked)


def test_logical_port_with_match_left_out_at_one_end_is_refused(linked):  # SCR 6.33, step 7f
	_pslverr_map(linked, "uart").is_informative = True
	_pslverr(linked).match = True
	message = (
		"of instance 'bus', but abstraction definition example.org:bus:apb4_rtl:1.0 sets match"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)
