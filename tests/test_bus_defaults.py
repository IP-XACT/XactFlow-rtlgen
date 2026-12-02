"""Step 7f: a logical port that only one end of an interconnection maps (IEEE 1685-2022 7.5.5
Rule A). Most cases unmap PSLVERR at uart's end of bus_to_uart, so that only bus.m0_pslverr_i,
an input, maps it, and give PSLVERR a default value in the APB abstraction definition."""
import copy
import dataclasses
import re

import ipxact
import pytest

from conftest import EXPECTED_SOC_A, xactflow_errors
from rtlgen import RtlExporter, _bus_nets, _instance_lines

ENDS = {"bus": 0, "uart": 1}  # the ends of bus_to_uart


def _end(linked, instance):
	"""The end of bus_to_uart at an instance."""
	interconnection = next(i for i in linked.interconnections if i.name == "bus_to_uart")
	return interconnection.endpoints[ENDS[instance]]


def _reference(linked, instance):
	"""The abstractionRef of an end of bus_to_uart."""
	return _end(linked, instance).bus_interface.abstraction_types[0].abstraction_ref


def _definition(linked):
	"""The APB abstraction definition, which every interconnection of the example uses."""
	return linked.library.get_abstraction_definition(_reference(linked, "bus").vlnv)


def _abstraction_port(linked, logical="PSLVERR"):
	return next(p for p in _definition(linked).ports if p.logical_name == logical)


def _unmap(linked, instance, logical="PSLVERR"):
	"""Remove the port map of a logical port at one end of bus_to_uart."""
	port_maps = _end(linked, instance).bus_interface.abstraction_types[0].port_maps
	port_maps[:] = [m for m in port_maps if m.logical_port != logical]


def _default(linked, value, logical="PSLVERR"):
	"""Give a logical port of the abstraction definition a default value."""
	_abstraction_port(linked, logical).wire.default_value = ipxact.Expression(value=value)


def _ports(linked, instance):
	return linked.instances[instance].component.model.ports


def _tie(linked, port, value):
	"""Add an ad hoc connection 'tie' that ties a port of bus to value."""
	linked.design.ad_hoc_connections.append(
		ipxact.AdHocConnection(name="tie", tied_value=ipxact.Expression(value=value))
	)
	template = linked.ad_hoc_connections["uart_irq_o_to_cpu_irq_i"][0]
	linked.ad_hoc_connections["tie"] = [dataclasses.replace(
		template,
		instance=linked.instances["bus"],
		port=next(p for p in _ports(linked, "bus") if p.name == port),
	)]


# Decision 2: the default is a sized constant in the input's connection, with no net.

@pytest.mark.parametrize(
	"logical, value, port, written",
	[
		("PSLVERR", "1", "m0_pslverr_i", "1'b1"),
		("PRDATA", "32'hDEADBEEF", "m0_prdata_i", "32'hdeadbeef"),
	],
)
def test_default_is_written_in_the_inputs_connection(linked, logical, value, port, written):
	_unmap(linked, "uart", logical)
	_default(linked, value, logical)
	groups, ports = _bus_nets(linked)
	assert f"bus_to_uart_{logical}" not in [net for net, width in dict(groups)["bus_to_uart"]]
	assert ports["bus"][port] == {None: written}


def test_export_writes_the_default_and_leaves_the_other_end_open(library, linked, tmp_path):
	_unmap(linked, "uart")
	_default(linked, "0")
	# PSLVERR is required on a target in the example's APB abstraction: optional here, or
	# XactFlow (SCR 6.8, from 0.5.1) refuses uart's unmapped PSLVERR before rtlgen runs.
	wire = _abstraction_port(linked).wire
	wire.on_target = dataclasses.replace(wire.on_target, presence=ipxact.Presence.OPTIONAL)
	RtlExporter().export(library, tmp_path)
	expected = (
		EXPECTED_SOC_A
		.replace("  wire bus_to_uart_PSLVERR;\n", "")
		.replace(".m0_pslverr_i(bus_to_uart_PSLVERR)", ".m0_pslverr_i(1'b0)")
		.replace(".pslverr_o(bus_to_uart_PSLVERR)", ".pslverr_o()")  # mapped by no end: step 7a
	)
	assert (tmp_path / "soc_a.sv").read_text() == expected


# Decision 3: an output or inout that only one end maps is written open.

@pytest.mark.parametrize("direction", [ipxact.Direction.OUT, ipxact.Direction.INOUT])
def test_output_or_inout_mapped_by_one_end_is_left_open(linked, direction):
	_unmap(linked, "bus")  # only uart.pslverr_o maps PSLVERR
	ports = _ports(linked, "bus")
	ports[:] = [port for port in ports if port.name != "m0_pslverr_i"]  # else an open input (7a)
	next(p for p in _ports(linked, "uart") if p.name == "pslverr_o").wire.direction = direction
	_default(linked, "0")  # not used
	assert "    .pslverr_o()," in _instance_lines(linked)


# Decision 4: an input whose logical port has no default is an open input (step 7a).

def test_input_with_no_default_is_an_open_input(linked):
	_unmap(linked, "uart")
	message = "port 'm0_pslverr_i' of instance 'bus' is an input that no connection reaches"
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


def test_input_with_no_default_may_be_tied_ad_hoc(linked):
	_unmap(linked, "uart")
	_tie(linked, "m0_pslverr_i", "1")
	assert "    .m0_pslverr_i(1'b1),\n" in _instance_lines(linked)


# Decision 5: an input with a default may not be in an ad hoc connection as well.

def test_input_with_a_default_in_an_ad_hoc_connection_is_refused(linked):
	_unmap(linked, "uart")
	_default(linked, "0")
	_tie(linked, "m0_pslverr_i", "1")
	message = (
		"so its input 'm0_pslverr_i' takes the abstraction definition's default value, and it is "
		"also in ad hoc connection 'tie'"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


# Decision 6: a logical port with match must be mapped by both ends (SCR 6.33).

@pytest.mark.parametrize("unmapped, mapping", [("uart", "bus"), ("bus", "uart")])
def test_logical_port_with_match_mapped_by_one_end_is_refused(linked, unmapped, mapping):
	_unmap(linked, unmapped)
	_abstraction_port(linked).match = True
	message = (
		f"of instance '{mapping}', but abstraction definition example.org:bus:apb4_rtl:1.0 sets "
		"match on it, so both ends must map it (SCR 6.33)"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


# Decision 7: the value rules of step 7c, with the abstraction definition's parameters.

@pytest.mark.parametrize(
	"value, message",
	[
		("-1", "which works out to -1: a tie value can't be negative"),
		("'1", "fill literals ('0, '1, 'x, 'z) are not supported"),
		("'ff", "which cannot be worked out"),  # the standard's own example (Annex I)
	],
)
def test_default_rtlgen_cant_write_is_refused(linked, value, message):
	_unmap(linked, "uart")
	_default(linked, value)
	what = f"input 'm0_pslverr_i' (1 bit) takes the abstraction definition's default value {value}"
	with pytest.raises(ValueError, match=re.escape(what) + ".*" + re.escape(message)):
		_bus_nets(linked)


def test_default_takes_the_abstraction_definitions_parameters(linked):  # E.3.7
	baudrate = copy.copy(linked.instances["uart"].component.parameters[0])  # BAUDRATE = 115200
	_definition(linked).parameters.append(baudrate)
	_unmap(linked, "uart")
	_default(linked, "BAUDRATE/115200")
	assert _bus_nets(linked)[1]["bus"]["m0_pslverr_i"] == {None: "1'b1"}


@pytest.mark.parametrize(
	"change, message",
	[
		(
			lambda linked: _reference(linked, "bus").config_element_values.update(
				{"BAUDRATE": ipxact.Expression(value="1")}
			),
			"sets parameter values of abstraction definition example.org:bus:apb4_rtl:1.0",
		),
		(
			lambda linked: setattr(_abstraction_port(linked), "wire", None),
			"abstraction definition example.org:bus:apb4_rtl:1.0 defines 'PSLVERR' as a "
			"transactional port, not a wire port (SCR 6.13)",
		),
		(
			lambda linked: setattr(
				_end(linked, "bus").bus_interface.abstraction_types[0],
				"abstraction_ref",
				dataclasses.replace(_reference(linked, "bus"), name="missing"),
			),
			"its abstraction definition example.org:bus:missing:1.0 is not in the library",
		),
	],
)
def test_abstraction_rtlgen_cant_read_is_refused(linked, change, message):
	_unmap(linked, "uart")
	_default(linked, "0")
	change(linked)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


# The default slices (fix of 2026-12-02). Decision 1: a port map takes the logical bits it
# carries of the default, bit i of the default being logical bit i.

def _map(linked, instance, logical):
	port_maps = _end(linked, instance).bus_interface.abstraction_types[0].port_maps
	return next(m for m in port_maps if m.logical_port == logical)


def _range(left, right):
	return ipxact.Range(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))


def test_each_port_map_takes_the_logical_bits_it_carries_of_the_default(linked):
	_unmap(linked, "uart", "PRDATA")
	_default(linked, "32'h1234AB01", "PRDATA")
	middle = _map(linked, "bus", "PRDATA")
	middle.logical_range = _range("15", "8")
	middle.part_select = ipxact.PartSelect(range=_range("7", "0"))
	low = dataclasses.replace(
		middle, logical_range=_range("7", "0"), part_select=ipxact.PartSelect(range=_range("15", "8"))
	)
	high = dataclasses.replace(
		middle, logical_range=_range("31", "16"),
		part_select=ipxact.PartSelect(range=_range("31", "16")),
	)
	_end(linked, "bus").bus_interface.abstraction_types[0].port_maps.extend([low, high])
	expected = {(7, 0): "8'hab", (15, 8): "8'h1", (31, 16): "16'h1234"}
	assert _bus_nets(linked)[1]["bus"]["m0_prdata_i"] == expected


# Decision 2: the default must fit the logical port's width for the interface's mode, when the
# abstraction definition gives one, and may be any whole number when it gives none.

def _width(linked, logical, mode, value):
	"""Give a logical port a width for one mode, 'initiator' or 'target'."""
	wire = _abstraction_port(linked, logical).wire
	constraints = getattr(wire, f"on_{mode}") or ipxact.WireModeConstraints()
	width = ipxact.Expression(value=value)
	setattr(wire, f"on_{mode}", dataclasses.replace(constraints, width=width))


@pytest.mark.parametrize("value, written", [("2", "1'b0"), ("3", "1'b1")])
def test_default_of_a_logical_port_with_no_width_may_be_any_size(linked, value, written):
	_unmap(linked, "uart")
	_default(linked, value)  # PSLVERR: the abstraction definition gives it no width
	assert _bus_nets(linked)[1]["bus"]["m0_pslverr_i"] == {None: written}


@pytest.mark.parametrize(
	"logical, value, message",
	[
		("PSLVERR", "2", "which works out to 2: too big for logical port 'PSLVERR' (1 bit)"),
		(
			"PRDATA", "33'h100000000",
			"which works out to 4294967296: too big for logical port 'PRDATA' (32 bits)",
		),
	],
)
def test_default_too_big_for_the_logical_ports_width_is_refused(linked, logical, value, message):
	_unmap(linked, "uart", logical)
	_default(linked, value, logical)
	if logical == "PSLVERR":
		_width(linked, logical, "initiator", "1")  # bus's end of bus_to_uart is the initiator
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_width_is_the_one_for_the_interfaces_mode(linked):
	_unmap(linked, "uart")
	_default(linked, "2")
	_width(linked, "PSLVERR", "target", "1")
	assert _bus_nets(linked)[1]["bus"]["m0_pslverr_i"] == {None: "1'b0"}


def test_width_takes_the_abstraction_definitions_parameters(linked):  # E.3.7
	baudrate = copy.copy(linked.instances["uart"].component.parameters[0])  # BAUDRATE = 115200
	_definition(linked).parameters.append(baudrate)
	_unmap(linked, "uart")
	_default(linked, "2")
	_width(linked, "PSLVERR", "initiator", "BAUDRATE/115200")
	with pytest.raises(ValueError, match=re.escape("too big for logical port 'PSLVERR' (1 bit)")):
		_bus_nets(linked)


@pytest.mark.parametrize(
	"width, message",
	[
		("WIDTH", "which cannot be worked out"),
		("0", ": a width is a whole number of 1 or more"),
	],
)
def test_width_rtlgen_cant_work_out_is_refused(linked, width, message):
	_unmap(linked, "uart")
	_default(linked, "1")
	_width(linked, "PSLVERR", "initiator", width)
	what = f"and the width of logical port 'PSLVERR' is {width}"
	with pytest.raises(ValueError, match=re.escape(what) + ".*" + re.escape(message)):
		_bus_nets(linked)


def test_logical_port_the_definition_does_not_define_is_xactflows(linked):  # SCR 6.1 (D42)
	_unmap(linked, "uart")
	_abstraction_port(linked).logical_name = "PSLVERR_X"
	assert "SCR 6.1" in xactflow_errors(linked)
