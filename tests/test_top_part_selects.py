"""Step 7e: part selects at the top-port end of ad hoc connections. Each case changes the
example's design or components in the library and links it again. Many add a top output hash_o
[1:0] fed bit by bit, as Triglav's hash_o is: bit 1 from uart.irq_o (IRQ) and bit 0 from
debug.debug_req_o (DEBUG)."""
import copy
import re

import ipxact
import pytest
import xactflow

from conftest import EXPECTED_SOC_A
from rtlgen import RtlExporter, _ad_hoc_nets, _assign_lines, _instance_lines

IRQ = "uart_irq_o_to_cpu_irq_i"
DEBUG = "debug_debug_req_o_to_cpu_debug_req_i"
GPIO_I = "gpio_i_to_gpio_gpio_i"
GPIO_O = "gpio_o_to_gpio_gpio_o"
TX = "uart_tx_o_to_uart_tx_o"


def _range(left, right):
	"""A partSelect of [left:right]."""
	return ipxact.PartSelect(
		range=ipxact.Range(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))
	)


def _design(library):
	return next(library.targets(ipxact.Design))


def _link(library):
	return xactflow.link(_design(library), library)


def _connection(library, name):
	"""An ad hoc connection of the design."""
	return next(a for a in _design(library).ad_hoc_connections if a.name == name)


def _ports(library, instance=None):
	"""The ports of an instance's component, or of the component that holds the design."""
	linked = _link(library)
	component = linked.component if instance is None else linked.instances[instance].component
	return component.model.ports


def _port(library, instance, name):
	"""A port of an instance's component, or a top port for instance None."""
	return next(p for p in _ports(library, instance) if p.name == name)


def _set_range(library, instance, name, left, right):
	"""Give a port, an instance's or a top port, the range [left:right]."""
	_port(library, instance, name).wire.vectors = [
		ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))
	]


def _internal(library, connection, instance):
	"""An ad hoc connection's reference to a port of an instance."""
	return next(
		r for r in _connection(library, connection).internal_port_references
		if r.component_instance_ref == instance
	)


def _external(library, connection):
	"""An ad hoc connection's first top-port reference."""
	return _connection(library, connection).external_port_references[0]


def _to_top(library, connection, port, left, right):
	"""Add a reference to [left:right] of a top port to an ad hoc connection."""
	_connection(library, connection).external_port_references.append(
		ipxact.ExternalPortReference(port_ref=port, part_select=_range(left, right))
	)


def _tie_top(library, name, value, port, left, right):
	"""Add an ad hoc connection that ties [left:right] of a top port to value."""
	_design(library).ad_hoc_connections.append(
		ipxact.AdHocConnection(
			name=name,
			tied_value=ipxact.Expression(value=value),
			external_port_references=[
				ipxact.ExternalPortReference(port_ref=port, part_select=_range(left, right))
			],
		)
	)


def _add_hash(library):
	"""Add the top output hash_o [1:0]."""
	_ports(library).append(
		ipxact.Port(name="hash_o", wire=ipxact.WirePort(direction=ipxact.Direction.OUT))
	)
	_set_range(library, None, "hash_o", "1", "0")


def _hash(library):
	"""hash_o [1:0]: bit 1 from IRQ, bit 0 from DEBUG."""
	_add_hash(library)
	_to_top(library, IRQ, "hash_o", "1", "1")
	_to_top(library, DEBUG, "hash_o", "0", "0")


def _gpio_low(library, port="gpio_o"):
	"""gpio.<port> cut to [7:0], connected to <port>[7:0] only (gpio_o or gpio_i)."""
	_set_range(library, "gpio", port, "7", "0")
	_external(library, f"{port}_to_gpio_{port}").part_select = _range("7", "0")


# Decision 1: a top-port slice is the net, written as the slice.

def test_export_writes_the_slices(library, tmp_path):
	_hash(library)
	RtlExporter().export(library, tmp_path)
	expected = (
		EXPECTED_SOC_A
		.replace(
			"  output wire jtag_tdo_o\n", "  output wire jtag_tdo_o,\n  output wire [1:0] hash_o\n"
		)
		.replace(f"  wire {IRQ};\n  wire {DEBUG};\n", "")  # their nets are slices of hash_o
		.replace(f"({IRQ})", "(hash_o[1])")
		.replace(f"({DEBUG})", "(hash_o[0])")
	)
	assert (tmp_path / "soc_a.sv").read_text() == expected


def test_top_slices_inside_a_concatenation(library):  # with step 7d
	_hash(library)
	_set_range(library, "cpu", "irq_i", "1", "0")
	_internal(library, IRQ, "cpu").part_select = _range("1", "1")
	debug = _internal(library, DEBUG, "cpu")
	debug.port_ref, debug.part_select = "irq_i", _range("0", "0")
	ports = _ports(library, "cpu")
	ports[:] = [port for port in ports if port.name != "debug_req_i"]
	assert "    .irq_i({hash_o[1], hash_o[0]})" in _instance_lines(_link(library))


# Decision 2: opposite bit orders are refused.

def test_top_slice_against_a_port_of_opposite_bit_order_is_refused(library):
	_set_range(library, "gpio", "gpio_o", "0", "7")
	_external(library, GPIO_O).part_select = _range("7", "0")
	message = "opposite bit orders (gpio.gpio_o [0:7], top port gpio_o [7:0])"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(_link(library))


# Decision 3: which ranges are accepted.

@pytest.mark.parametrize(
	"left, right, message",
	[
		("16", "9", "[16:9], outside the port's bounds [15:0]"),
		("0", "7", "[0:7], which runs against the port's [15:0]"),
		("-1", "0", "the left bound of its range, -1, works out to -1, not a whole number of 0"),
		("7", "1.5", "the right bound of its range, 1.5, works out to 1.5, not a whole number"),
		("WIDTH", "0", "the left bound of its range, WIDTH, cannot be worked out"),
	],
)
def test_top_range_rtlgen_cant_select_is_refused(library, left, right, message):
	_external(library, GPIO_O).part_select = _range(left, right)
	prefix = f"ad hoc connection '{GPIO_O}' takes part of top port 'gpio_o'"
	with pytest.raises(ValueError, match="^" + re.escape(prefix) + ".*" + re.escape(message)):
		_ad_hoc_nets(_link(library))


def test_top_ports_bounds_take_the_components_parameters(library):  # D14, D8 item 3
	linked = _link(library)
	baudrate = copy.copy(linked.instances["uart"].component.parameters[0])  # BAUDRATE = 115200
	linked.component.parameters.append(baudrate)
	_set_range(library, None, "gpio_o", "BAUDRATE/7200-1", "0")  # [15:0]
	_gpio_low(library)
	_tie_top(library, "gpio_o_high", "0", "gpio_o", "15", "8")
	assert "    .gpio_o(gpio_o[7:0]),\n" in _instance_lines(_link(library))


def test_top_range_that_covers_the_whole_port_is_the_whole_port(library):
	_external(library, GPIO_O).part_select = _range("15", "0")
	linked = _link(library)
	assert _ad_hoc_nets(linked)[1]["gpio"]["gpio_o"] == {None: "gpio_o"}
	assert "    .gpio_o(gpio_o),\n" in _instance_lines(linked)


@pytest.mark.parametrize(
	"part_select, message",
	[
		(ipxact.PartSelect(indices=[ipxact.Expression(value="0")]), "by indices (partSelect)"),
		(ipxact.PartSelect(), "but its partSelect has no range"),
		(_range("0", "0"), "but the port is one bit with no range to select from"),
	],
)
def test_top_part_select_rtlgen_cant_write_is_refused(library, part_select, message):
	_external(library, TX).part_select = part_select  # uart_tx_o is one bit
	prefix = f"ad hoc connection '{TX}' takes part of top port 'uart_tx_o'"
	with pytest.raises(ValueError, match=re.escape(prefix) + ".*" + re.escape(message)):
		_ad_hoc_nets(_link(library))


# Decision 4: the same bits are one net; partial overlaps and nets between slices are refused.

def test_connections_at_the_same_top_bits_are_one_net(library):
	_add_hash(library)
	_to_top(library, IRQ, "hash_o", "1", "1")
	_to_top(library, DEBUG, "hash_o", "1", "1")
	_tie_top(library, "hash_spare", "0", "hash_o", "0", "0")
	nets, ports = _ad_hoc_nets(_link(library))
	assert ports["uart"]["irq_o"] == {None: "hash_o[1]"}
	assert ports["debug"]["debug_req_o"] == {None: "hash_o[1]"}


@pytest.mark.parametrize(
	"selected, tied, message",
	[
		(("7", "0"), ("9", "6"), "([7:0] and [9:6])"),
		(None, ("3", "0"), "(the whole port and [3:0])"),
	],
)
def test_connections_at_top_bits_that_partly_overlap_are_refused(library, selected, tied, message):
	if selected:
		_gpio_low(library)
	_tie_top(library, "gpio_o_tie", "0", "gpio_o", *tied)
	who = f"ad hoc connections '{GPIO_O}' and 'gpio_o_tie' reach top port 'gpio_o'"
	with pytest.raises(ValueError, match=re.escape(f"{who} at bits that partly overlap {message}")):
		_ad_hoc_nets(_link(library))


def test_net_between_two_slices_of_a_top_port_is_refused(library):
	_add_hash(library)
	_to_top(library, IRQ, "hash_o", "1", "1")
	_to_top(library, IRQ, "hash_o", "0", "0")
	with pytest.raises(ValueError, match=re.escape("joins top ports 'hash_o[1]', 'hash_o[0]'")):
		_ad_hoc_nets(_link(library))


# Decision 5: top-port bits that no connection reaches.

@pytest.mark.parametrize(
	"selected, tied, missing",
	[
		(("7", "0"), None, "bits [15:8] are"),
		(("11", "4"), None, "bits [15:12], [3:0] are"),
		(("7", "0"), ("11", "8"), "bits [15:12] are"),  # a tie reaches only its own bits
	],
)
def test_top_output_bits_no_connection_reaches_are_refused(library, selected, tied, missing):
	_set_range(library, "gpio", "gpio_o", "7", "0")
	_external(library, GPIO_O).part_select = _range(*selected)
	if tied:
		_tie_top(library, "gpio_o_tie", "0", "gpio_o", *tied)
	message = (
		f"top output 'gpio_o' of component example.org:design:soc_a.component:1.0: {missing} "
		"not reached"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(_link(library))


def test_top_output_slice_that_nothing_drives_is_refused(library):
	_hash(library)
	connection = _connection(library, DEBUG)
	connection.internal_port_references = [
		r for r in connection.internal_port_references if r.component_instance_ref != "debug"
	]
	message = f"ad hoc connection '{DEBUG}' reaches top output 'hash_o[0]', but no output or inout"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(_link(library))


@pytest.mark.parametrize("tied_open", [False, True])  # 'open': decision 6
def test_top_input_bits_no_connection_reaches_are_unused(library, tied_open):
	_gpio_low(library, "gpio_i")
	if tied_open:
		_tie_top(library, "gpio_i_high", "open", "gpio_i", "15", "8")
	linked = _link(library)
	assert "    .gpio_i(gpio_i[7:0]),\n" in _instance_lines(linked)
	assert _assign_lines(linked) == ""


def test_instance_output_on_a_top_input_slice_is_refused(library):
	_gpio_low(library, "gpio_i")
	_port(library, "gpio", "gpio_i").wire.direction = ipxact.Direction.OUT
	message = f"ad hoc connection '{GPIO_I}' drives top input 'gpio_i[7:0]' from instance output(s)"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(_link(library))


# Decision 6: ties on a top-port slice.

@pytest.mark.parametrize(
	"value, assigns", [("8'h5a", "  assign gpio_o[15:8] = 8'h5a;\n\n"), ("open", "")]
)
def test_tie_on_a_top_output_slice(library, value, assigns):
	_gpio_low(library)
	_tie_top(library, "gpio_o_high", value, "gpio_o", "15", "8")
	linked = _link(library)
	assert "    .gpio_o(gpio_o[7:0]),\n" in _instance_lines(linked)  # 'open' bits count as reached
	assert _assign_lines(linked) == assigns


@pytest.mark.parametrize(
	"value, message",
	[
		("default", "an output has no default value (SCR 6.23)"),
		(
			"9'h100",
			"ties bits [15:8] of top port 'gpio_o' (8 bits) to 9'h100, which works out to 256",
		),
	],
)
def test_tie_on_a_top_output_slice_rtlgen_cant_write_is_refused(library, value, message):
	_gpio_low(library)
	_tie_top(library, "gpio_o_high", value, "gpio_o", "15", "8")
	with pytest.raises(ValueError, match=re.escape(message)):
		_assign_lines(_link(library))


@pytest.mark.parametrize(
	"direction, kind", [(ipxact.Direction.IN, "an input"), (ipxact.Direction.INOUT, "an inout")]
)
def test_tie_on_a_top_input_or_inout_slice_is_refused(library, direction, kind):
	_port(library, None, "gpio_i").wire.direction = direction
	_gpio_low(library, "gpio_i")
	_tie_top(library, "gpio_i_high", "0", "gpio_i", "15", "8")
	message = f"ties bits [15:8] of top port 'gpio_i', {kind}, to a value"
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(_link(library))


def test_tie_and_net_at_the_same_top_bits_are_refused(library):  # step 7c decision 6, by bits
	_gpio_low(library)
	_tie_top(library, "gpio_o_low", "0", "gpio_o", "7", "0")
	message = (
		"bits [7:0] of top port 'gpio_o' are tied by ad hoc connection 'gpio_o_low' and are also "
		f"in ad hoc connection '{GPIO_O}'"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(_link(library))
