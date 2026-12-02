"""Step 9c: an output that several nets share. It stays on the first bus net it is on, and every
other net it is on, a bus net or an ad hoc one, is driven from that net by an assign. Each case
makes the bus's outputs shared: m0_paddr_o is on bus_to_uart's PADDR net."""
import copy
import dataclasses
import re

import ipxact
import pytest

from rtlgen import _assign_lines, _bus_nets, _instance_lines, _module_text

IRQ = "uart_irq_o_to_cpu_irq_i"
TX = "uart_tx_o_to_uart_tx_o"
GPIO_O = "gpio_o_to_gpio_gpio_o"


def _bus_interface(linked, instance, name):
	"""A bus interface of an instance's component."""
	component = linked.instances[instance].component
	return next(b for b in component.bus_interfaces if b.name == name)


def _port_map(linked, instance, bus_interface, logical):
	"""The port map of a logical port in a bus interface of an instance's component."""
	maps = _bus_interface(linked, instance, bus_interface).abstraction_types[0].port_maps
	return next(m for m in maps if m.logical_port == logical)


def _port(linked, instance, port_name):
	"""A port of an instance's component."""
	return next(p for p in linked.instances[instance].component.model.ports if p.name == port_name)


def _range(left, right):
	return ipxact.Range(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))


def _vector(left, right):
	return ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))


def _select(port_map, left, right):
	"""Make a port map take [left:right] of its physical port."""
	port_map.part_select = ipxact.PartSelect(range=_range(left, right))


def _share(linked, bus_interface="m1", logical="PADDR", port="m0_paddr_o"):
	"""Map a logical port of one of the bus's interfaces to port, which m0 also maps."""
	_port_map(linked, "bus", bus_interface, logical).physical_port = port


def _add_port_map(linked, bus_interface, physical, left, right):
	"""Add a port map of PADDR in a bus interface of the bus, to physical as logical bits
	[left:right]: the PADDR net is then wider than m0_paddr_o."""
	port_map = copy.deepcopy(_port_map(linked, "bus", bus_interface, "PADDR"))
	port_map.physical_port = physical
	port_map.logical_range = _range(left, right)
	_bus_interface(linked, "bus", bus_interface).abstraction_types[0].port_maps.append(port_map)


def _tap(linked, connection, port, bits=None, keep=False):
	"""Make an ad hoc connection take port of the bus, or bits [left:right] of it, in place of its
	first instance port, or next to it when keep."""
	reference = linked.ad_hoc_connections[connection][0]
	source = dataclasses.replace(
		reference.source,
		component_instance_ref="bus",
		port_ref=port,
		part_select=None if bits is None else ipxact.PartSelect(range=_range(*bits)),
	)
	tap = dataclasses.replace(
		reference, instance=linked.instances["bus"], port=_port(linked, "bus", port), source=source
	)
	if keep:
		linked.ad_hoc_connections[connection].append(tap)
	else:
		linked.ad_hoc_connections[connection][0] = tap


# Decisions 1 and 2: an output on several bus nets, the whole of each.

def test_output_on_two_bus_nets_drives_the_second_from_the_first(linked):
	_share(linked)
	lines = _instance_lines(linked)
	assert "    .m0_paddr_o(bus_to_uart_PADDR)" in lines
	assert "    .m1_paddr_o()" in lines
	assert lines.count(".paddr_i(bus_to_gpio_PADDR)") == 1
	assert "  assign bus_to_gpio_PADDR = bus_to_uart_PADDR;\n" in _assign_lines(linked)
	groups, _ = _bus_nets(linked)
	assert ("bus_to_gpio_PADDR", 32) in dict(groups)["bus_to_gpio"]


def test_output_on_three_bus_nets_drives_each_from_the_first(linked):
	_share(linked, "m1")
	_share(linked, "m2")
	assert _assign_lines(linked) == (
		"  assign bus_to_gpio_PADDR = bus_to_uart_PADDR;\n"
		"  assign bus_to_debug_PADDR = bus_to_uart_PADDR;\n"
		"\n"
	)


def test_module_with_an_output_on_two_bus_nets(linked):
	_share(linked)
	text = _module_text(linked, "soc_a")
	wire = text.index("  wire [31:0] bus_to_gpio_PADDR;\n")
	assign = text.index("  assign bus_to_gpio_PADDR = bus_to_uart_PADDR;\n")
	instance = text.index("    .m0_paddr_o(bus_to_uart_PADDR)")
	assert wire < assign < instance


def test_output_that_is_part_of_a_net_it_shares_is_refused(linked):
	_share(linked)
	_add_port_map(linked, "m1", "m1_paddr_o", "63", "32")
	message = (
		"port 'm0_paddr_o' of instance 'bus' is on bus nets 'bus_to_uart_PADDR' and "
		"'bus_to_gpio_PADDR', but only part of 'bus_to_gpio_PADDR' (bus_to_gpio_PADDR[31:0]): an "
		"output on several nets is supported only as the whole of each"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_output_that_is_part_of_its_first_net_is_refused(linked):
	_add_port_map(linked, "m0", "m1_paddr_o", "63", "32")
	_share(linked)
	message = (
		"port 'm0_paddr_o' of instance 'bus' is on bus nets 'bus_to_uart_PADDR' and "
		"'bus_to_gpio_PADDR', but only part of 'bus_to_uart_PADDR' (bus_to_uart_PADDR[31:0])"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_output_bits_that_partly_overlap_across_nets_are_refused(linked):
	_share(linked)
	_select(_port_map(linked, "bus", "m1", "PADDR"), "15", "0")
	_select(_port_map(linked, "gpio", "apb", "PADDR"), "15", "0")
	message = (
		"bits [15:0] of port 'm0_paddr_o' of instance 'bus' are on bus net 'bus_to_gpio_PADDR' "
		"of interconnection 'bus_to_gpio', and port 'm0_paddr_o' of instance 'bus' on bus net "
		"'bus_to_uart_PADDR' of interconnection 'bus_to_uart': a port bit can't be on both"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_input_on_two_bus_nets_is_refused(linked):
	_share(linked, "s1", "PADDR", "s0_paddr_i")
	message = (
		"port 's0_paddr_i' of instance 'bus' is on bus net 'debug_to_bus_PADDR' of interconnection "
		"'debug_to_bus', and port 's0_paddr_i' of instance 'bus' on bus net 'cpu_to_bus_PADDR' of "
		"interconnection 'cpu_to_bus': a port bit can't be on both"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_inout_on_two_bus_nets_is_refused(linked):
	_share(linked)
	_port(linked, "bus", "m0_paddr_o").wire.direction = ipxact.Direction.INOUT
	with pytest.raises(ValueError, match="a port bit can't be on both"):
		_bus_nets(linked)


# Decision 3: an output on a bus net that ad hoc connections also take.

def test_output_taken_by_an_ad_hoc_connection_drives_its_net(linked):
	_tap(linked, GPIO_O, "m0_paddr_o", ("15", "0"))
	lines = _instance_lines(linked)
	assert "    .m0_paddr_o(bus_to_uart_PADDR)" in lines
	assert "    .gpio_o()" in lines
	assert "  assign gpio_o = bus_to_uart_PADDR[15:0];\n" in _assign_lines(linked)


def test_whole_one_bit_output_taken_by_an_ad_hoc_connection(linked):
	_tap(linked, TX, "m0_psel_o")
	assert "    .m0_psel_o(bus_to_uart_PSEL)" in _instance_lines(linked)
	assert "  assign uart_tx_o = bus_to_uart_PSEL;\n" in _assign_lines(linked)


def test_output_taken_by_an_ad_hoc_net_between_instances(linked):
	_tap(linked, IRQ, "m0_paddr_o", ("0", "0"))
	lines = _instance_lines(linked)
	assert "    .irq_i(uart_irq_o_to_cpu_irq_i)" in lines
	assert "    .irq_o()" in lines
	assert "  assign uart_irq_o_to_cpu_irq_i = bus_to_uart_PADDR[0];\n" in _assign_lines(linked)
	assert "  wire uart_irq_o_to_cpu_irq_i;\n" in _module_text(linked, "soc_a")


@pytest.mark.parametrize(
	"bounds, taken, written",
	[
		(("31", "0"), ("31", "28"), "bus_to_uart_PADDR[31:28]"),
		(("31", "0"), ("3", "0"), "bus_to_uart_PADDR[3:0]"),
		(("0", "31"), ("0", "3"), "bus_to_uart_PADDR[31:28]"),
		(("0", "31"), ("28", "31"), "bus_to_uart_PADDR[3:0]"),
		(("32", "1"), ("32", "29"), "bus_to_uart_PADDR[31:28]"),
	],
)
def test_ad_hoc_net_takes_the_bus_net_bits_its_port_bits_carry(linked, bounds, taken, written):
	for instance, port in (("bus", "m0_paddr_o"), ("uart", "paddr_i")):
		_port(linked, instance, port).wire.vectors = [_vector(*bounds)]
	_tap(linked, IRQ, "m0_paddr_o", taken)
	_port(linked, "cpu", "irq_i").wire.vectors = [_vector(taken[0], taken[1])]
	assert f"  assign uart_irq_o_to_cpu_irq_i = {written};\n" in _assign_lines(linked)


def test_ad_hoc_net_takes_the_bus_net_bits_of_a_part_select(linked):
	_select(_port_map(linked, "bus", "m0", "PADDR"), "31", "16")
	_select(_port_map(linked, "uart", "apb", "PADDR"), "15", "0")
	_tap(linked, IRQ, "m0_paddr_o", ("19", "16"))
	_port(linked, "cpu", "irq_i").wire.vectors = [_vector("3", "0")]
	assert "  assign uart_irq_o_to_cpu_irq_i = bus_to_uart_PADDR[3:0];\n" in _assign_lines(linked)


def test_output_in_parts_leaves_out_the_ad_hoc_piece_its_bus_net_drives(linked):
	_select(_port_map(linked, "bus", "m0", "PADDR"), "31", "16")
	_port(linked, "uart", "paddr_i").wire.vectors = [_vector("15", "0")]
	_tap(linked, IRQ, "m0_paddr_o", ("31", "28"))
	_port(linked, "cpu", "irq_i").wire.vectors = [_vector("3", "0")]
	lines = _instance_lines(linked)
	assert "    .m0_paddr_o({bus_to_uart_PADDR, bus_m0_paddr_o_15_0})" in lines
	assert "  assign uart_irq_o_to_cpu_irq_i = bus_to_uart_PADDR[15:12];\n" in _assign_lines(linked)


def test_output_on_two_bus_nets_and_an_ad_hoc_net(linked):
	_share(linked)
	_tap(linked, GPIO_O, "m0_paddr_o", ("15", "0"))
	assert _assign_lines(linked) == (
		"  assign gpio_o = bus_to_uart_PADDR[15:0];\n"
		"  assign bus_to_gpio_PADDR = bus_to_uart_PADDR;\n"
		"\n"
	)


def test_ad_hoc_net_with_another_driver_is_refused(linked):
	_tap(linked, IRQ, "m0_paddr_o", ("0", "0"), keep=True)
	message = (
		f"port 'm0_paddr_o' of instance 'bus' is on bus net 'bus_to_uart_PADDR' and in ad hoc "
		f"connection '{IRQ}', whose net '{IRQ}' port 'irq_o' of instance 'uart' also drives: it "
		"would have two drivers (SCR 6.9)"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


def test_ad_hoc_net_with_an_inout_driver_is_refused(linked):
	_tap(linked, IRQ, "m0_paddr_o", ("0", "0"), keep=True)
	_port(linked, "uart", "irq_o").wire.direction = ipxact.Direction.INOUT
	with pytest.raises(ValueError, match=re.escape("it would have two drivers (SCR 6.9)")):
		_bus_nets(linked)


def test_ad_hoc_net_with_another_input_is_accepted(linked):
	_tap(linked, IRQ, "m0_paddr_o", ("0", "0"), keep=True)
	_port(linked, "uart", "irq_o").wire.direction = ipxact.Direction.IN
	assert "  assign uart_irq_o_to_cpu_irq_i = bus_to_uart_PADDR[0];\n" in _assign_lines(linked)


def test_output_that_is_part_of_its_bus_net_and_taken_ad_hoc_is_refused(linked):
	_add_port_map(linked, "m0", "m1_paddr_o", "63", "32")
	_tap(linked, GPIO_O, "m0_paddr_o", ("15", "0"))
	message = (
		"port 'm0_paddr_o' of instance 'bus' is on bus net 'bus_to_uart_PADDR' and in ad hoc "
		f"connection '{GPIO_O}', but only part of 'bus_to_uart_PADDR' (bus_to_uart_PADDR[31:0]): "
		"an output that an ad hoc connection also takes is supported only as the whole of its bus "
		"net"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)


@pytest.mark.parametrize("taken, width", [(("27", "20"), "7"), (("11", "4"), "7"), (None, "31")])
def test_ad_hoc_bits_outside_the_bus_piece_are_refused(linked, taken, width):
	_select(_port_map(linked, "bus", "m0", "PADDR"), "23", "8")
	_select(_port_map(linked, "uart", "apb", "PADDR"), "15", "0")
	_tap(linked, IRQ, "m0_paddr_o", taken)
	_port(linked, "cpu", "irq_i").wire.vectors = [_vector(width, "0")]
	with pytest.raises(ValueError, match="a port bit can't be on both"):
		_bus_nets(linked)


def test_input_on_a_bus_net_and_in_an_ad_hoc_connection_is_refused(linked):
	_tap(linked, IRQ, "s0_paddr_i", ("0", "0"))
	with pytest.raises(ValueError, match="a port bit can't be on both"):
		_bus_nets(linked)


def test_tied_output_on_a_bus_net_is_refused(linked):
	_tap(linked, IRQ, "m0_paddr_o", ("0", "0"))
	next(a for a in linked.design.ad_hoc_connections if a.name == IRQ).tied_value = (
		ipxact.Expression(value="open")
	)
	linked.ad_hoc_connections[IRQ][1:] = []
	with pytest.raises(ValueError, match="tied by ad hoc connection"):
		_bus_nets(linked)
