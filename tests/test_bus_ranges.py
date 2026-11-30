"""Step 7g: logical ranges and partSelects in the port maps of bus interconnections. The cases
change bus_to_uart: bus (end 0) is the initiator and uart (end 1) the target. Several pack PSEL
and PENABLE into one 2-bit port of uart, psel_i, as Triglav's interconnects pack one bus per
slice of a wide port."""
import dataclasses
import re

import ipxact
import pytest

from conftest import EXPECTED_SOC_A
from rtlgen import RtlExporter, _bus_nets, _instance_lines

ENDS = {"bus": 0, "uart": 1}


def _expression(value):
	return ipxact.Expression(value=value)


def _range(left, right):
	return ipxact.Range(left=_expression(left), right=_expression(right))


def _end(linked, instance):
	interconnection = next(i for i in linked.interconnections if i.name == "bus_to_uart")
	return interconnection.endpoints[ENDS[instance]]


def _map(linked, instance, logical):
	"""The port map of a logical port at one end of bus_to_uart."""
	port_maps = _end(linked, instance).bus_interface.abstraction_types[0].port_maps
	return next(m for m in port_maps if m.logical_port == logical)


def _ports(linked, instance):
	return linked.instances[instance].component.model.ports


def _port(linked, instance, name):
	return next(p for p in _ports(linked, instance) if p.name == name)


def _set_range(linked, instance, name, left, right):
	_port(linked, instance, name).wire.vectors = [
		ipxact.Vector(left=_expression(left), right=_expression(right))
	]


def _pack_psel(linked):
	"""uart.psel_i [1:0] carries PSEL at bit 1 and PENABLE at bit 0; penable_i is removed."""
	_set_range(linked, "uart", "psel_i", "1", "0")
	_map(linked, "uart", "PSEL").part_select = ipxact.PartSelect(range=_range("1", "1"))
	penable = _map(linked, "uart", "PENABLE")
	penable.physical_port = "psel_i"
	penable.part_select = ipxact.PartSelect(range=_range("0", "0"))
	ports = _ports(linked, "uart")
	ports[:] = [port for port in ports if port.name != "penable_i"]


def _tie_psel_bit_0(linked, value):
	"""Add an ad hoc connection 'tie' that ties uart.psel_i[0] to value."""
	linked.design.ad_hoc_connections.append(
		ipxact.AdHocConnection(name="tie", tied_value=_expression(value))
	)
	template = linked.ad_hoc_connections["uart_irq_o_to_cpu_irq_i"][0]
	source = dataclasses.replace(
		template.source, component_instance_ref="uart", port_ref="psel_i",
		part_select=ipxact.PartSelect(range=_range("0", "0")),
	)
	linked.ad_hoc_connections["tie"] = [dataclasses.replace(
		template, instance=linked.instances["uart"], port=_port(linked, "uart", "psel_i"),
		source=source,
	)]


# Decision 1: one net per logical port, numbered like it, covering every bit either end maps.

@pytest.mark.parametrize(
	"bounds, logical_range, written",
	[
		(("5", "0"), None, "bus_to_uart_PADDR[5:0]"),  # no logical range: [W-1:0] (B.1.7 b)
		(("5", "0"), ("5", "0"), "bus_to_uart_PADDR[5:0]"),
		(("0", "0"), None, "bus_to_uart_PADDR[0]"),
	],
)
def test_narrow_target_takes_a_slice_of_the_net(linked, bounds, logical_range, written):
	_set_range(linked, "uart", "paddr_i", *bounds)
	if logical_range:
		_map(linked, "uart", "PADDR").logical_range = _range(*logical_range)
	groups, ports = _bus_nets(linked)
	assert dict(groups[2][1])["bus_to_uart_PADDR"] == 32
	assert ports["bus"]["m0_paddr_o"] == {None: "bus_to_uart_PADDR"}
	assert ports["uart"]["paddr_i"] == {None: written}


def test_export_writes_the_slice(library, linked, tmp_path):
	_set_range(linked, "uart", "paddr_i", "5", "0")
	RtlExporter().export(library, tmp_path)
	expected = EXPECTED_SOC_A.replace(
		"    .paddr_i(bus_to_uart_PADDR),\n", "    .paddr_i(bus_to_uart_PADDR[5:0]),\n"
	)
	assert (tmp_path / "soc_a.sv").read_text() == expected


# Decision 2: bits only one end maps: an output's are driven and not read, an input's refused.

def test_input_bits_only_its_end_maps_are_refused(linked):
	_set_range(linked, "uart", "paddr_i", "63", "0")
	message = (
		"port 'paddr_i' of instance 'uart', an input, carries logical bits [63:32] of bus net "
		"'bus_to_uart_PADDR', which only its own end maps"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


# Decision 3: a port reached in parts is a concatenation; bus and ad hoc pieces may share it.

def test_port_packed_with_two_logical_ports_is_a_concatenation(linked):
	_pack_psel(linked)
	assert "    .psel_i({bus_to_uart_PSEL, bus_to_uart_PENABLE}),\n" in _instance_lines(linked)


def test_input_bits_no_port_map_reaches_are_refused(linked):  # step 7d decision 5
	_set_range(linked, "uart", "psel_i", "1", "0")
	_map(linked, "uart", "PSEL").part_select = ipxact.PartSelect(range=_range("1", "1"))
	message = (
		"bits [0:0] of port 'psel_i' of instance 'uart', an input, are reached by no connection"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


def test_bits_no_port_map_reaches_may_be_tied_ad_hoc(linked):
	_set_range(linked, "uart", "psel_i", "1", "0")
	_map(linked, "uart", "PSEL").part_select = ipxact.PartSelect(range=_range("1", "1"))
	_tie_psel_bit_0(linked, "0")
	assert "    .psel_i({bus_to_uart_PSEL, 1'b0}),\n" in _instance_lines(linked)


def test_bits_on_a_bus_net_and_tied_ad_hoc_are_refused(linked):
	_pack_psel(linked)
	_tie_psel_bit_0(linked, "0")
	message = (
		"bits [0:0] of port 'psel_i' of instance 'uart' are on bus net 'bus_to_uart_PENABLE' of "
		"interconnection 'bus_to_uart' and are tied by ad hoc connection 'tie'"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_default_fills_its_slice(linked):  # with step 7f
	_pack_psel(linked)
	port_maps = _end(linked, "bus").bus_interface.abstraction_types[0].port_maps
	port_maps[:] = [m for m in port_maps if m.logical_port != "PSEL"]
	definition = linked.library.get_abstraction_definition(
		_end(linked, "bus").bus_interface.abstraction_types[0].abstraction_ref.vlnv
	)
	psel = next(p for p in definition.ports if p.logical_name == "PSEL")
	psel.wire.default_value = _expression("1")
	expected = {(1, 1): "1'b1", (0, 0): "bus_to_uart_PENABLE"}
	assert _bus_nets(linked)[1]["uart"]["psel_i"] == expected


# Decision 4: which ranges are accepted.

def test_part_select_takes_the_instances_parameters(linked):
	_pack_psel(linked)
	_map(linked, "uart", "PSEL").part_select = ipxact.PartSelect(
		range=_range("BAUDRATE/9600", "BAUDRATE/9600")  # uart's BAUDRATE is 9600 in the design
	)
	assert "    .psel_i({bus_to_uart_PSEL, bus_to_uart_PENABLE}),\n" in _instance_lines(linked)


def test_logical_port_mapped_twice_at_separate_bits(linked):  # SCR 6.20
	paddr = _map(linked, "uart", "PADDR")
	paddr.logical_range = _range("31", "16")
	paddr.part_select = ipxact.PartSelect(range=_range("31", "16"))
	low = dataclasses.replace(
		paddr, logical_range=_range("15", "0"),
		part_select=ipxact.PartSelect(range=_range("15", "0")),
	)
	_end(linked, "uart").bus_interface.abstraction_types[0].port_maps.append(low)
	expected = {(31, 16): "bus_to_uart_PADDR[31:16]", (15, 0): "bus_to_uart_PADDR[15:0]"}
	assert _bus_nets(linked)[1]["uart"]["paddr_i"] == expected


@pytest.mark.parametrize(
	"part_select, logical_range, message",
	[
		(("40", "33"), None, "to part of port 'paddr_i' [40:33], outside the port's bounds [31:0]"),
		(("7", "0"), ("15", "0"), "as logical bits [15:0] (16 bits) to 8 physical bits"),
		(None, ("-1", "0"), "the left bound of its range, -1, works out to -1"),
		(("7", "0"), ("0", "7"), "as logical bits [0:7], an ascending range"),  # decision 5
		(("0", "7"), None, "[0:7], which runs against the port's [31:0]"),  # decision 5
	],
)
def test_range_rtlgen_cant_map_is_refused(linked, part_select, logical_range, message):
	paddr = _map(linked, "uart", "PADDR")
	if part_select:
		paddr.part_select = ipxact.PartSelect(range=_range(*part_select))
	if logical_range:
		paddr.logical_range = _range(*logical_range)
	prefix = "bus interface 'apb' of instance 'uart' in interconnection 'bus_to_uart' maps logical "
	with pytest.raises(ValueError, match=re.escape(prefix) + ".*" + re.escape(message)):
		_bus_nets(linked)
