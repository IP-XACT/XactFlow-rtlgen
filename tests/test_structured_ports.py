"""Step 9b: structured ports, as Triglav has them: a packed struct named by its typeName alone,
joined whole by an ad hoc connection to a top port of the same type. Each case turns ports of
the linked example into such ports."""
import dataclasses
import re

import ipxact
import pytest

from rtlgen import _ad_hoc_nets, _bus_nets, _instance_lines, _module_text, _top_port_lines

IRQ = "uart_irq_o_to_cpu_irq_i"
RX = "uart_rx_i_to_uart_rx_i"
TX = "uart_tx_o_to_uart_tx_o"
IN = ipxact.Direction.IN
OUT = ipxact.Direction.OUT


def _port(linked, instance, port_name):
	"""A port of an instance's component."""
	return next(p for p in linked.instances[instance].component.model.ports if p.name == port_name)


def _top_port(linked, port_name):
	"""A port of the component that holds the design."""
	return next(p for p in linked.component.model.ports if p.name == port_name)


def _struct(port, type_name="pad_pkg::gpio_t", direction=None):
	"""Make a port a packed struct of type type_name, keeping its direction unless one is given."""
	if direction is None:
		direction = port.wire.direction if port.wire is not None else port.structured.direction
	port.wire = None
	port.structured = ipxact.StructuredPort(
		struct_type="struct",
		direction=direction,
		struct_port_type_defs=[ipxact.StructPortTypeDef(type_name=type_name)],
	)
	return port


def _struct_tx(linked, inner="pad_pkg::gpio_t", outer="pad_pkg::gpio_t"):
	"""Make uart.tx_o and the top port uart_tx_o, which TX joins, structs."""
	_struct(_port(linked, "uart", "tx_o"), inner)
	_struct(_top_port(linked, "uart_tx_o"), outer)


def _add_port(linked, instance, name, direction):
	"""Add a structured port to an instance's component."""
	port = ipxact.Port(name=name)
	_struct(port, direction=direction)
	linked.instances[instance].component.model.ports.append(port)
	return port


# Decision 1: which structured ports, and how the type is written.

@pytest.mark.parametrize(
	"type_name, written",
	[
		("gpio_t", "gpio_t"),
		("pad_pkg::gpio_t", "pad_pkg::gpio_t"),
		("pad_pkg::slvs_driver_t[4:0]", "pad_pkg::slvs_driver_t[4:0]"),
		("pad_pkg::gpio_t[7:0][0:1]", "pad_pkg::gpio_t[7:0][0:1]"),
		("  pad_pkg::gpio_t [ 7 : 0 ]  ", "pad_pkg::gpio_t [ 7 : 0 ]"),
		("_p$1::t$_2", "_p$1::t$_2"),
	],
)
def test_structured_top_port_is_declared_with_its_type(linked, type_name, written):
	_struct_tx(linked, type_name, type_name)
	assert f"  output {written} uart_tx_o" in _top_port_lines(linked)


def test_structured_top_input_is_declared_with_its_type(linked):
	_struct(_port(linked, "uart", "rx_i"))
	_struct(_top_port(linked, "uart_rx_i"))
	assert "  input pad_pkg::gpio_t uart_rx_i" in _top_port_lines(linked)


def _unpacked(structured):
	structured.packed = False


def _phantom(structured):
	structured.phantom = True


def _sub_port(structured):
	structured.sub_ports = [ipxact.SubPort(name="pe")]


def _vector(structured):
	structured.vectors = [
		ipxact.Vector(left=ipxact.Expression(value="3"), right=ipxact.Expression(value="0"))
	]


def _two_definitions(structured):
	structured.struct_port_type_defs.append(ipxact.StructPortTypeDef(type_name="pad_pkg::b_t"))


def _type_parameters(structured):
	structured.struct_port_type_defs[0].type_parameters = ["WIDTH"]


@pytest.mark.parametrize(
	"change, message",
	[
		(lambda s: setattr(s, "struct_type", "union"), "of kind 'union': only struct"),
		(lambda s: setattr(s, "struct_type", "interface"), "of kind 'interface': only struct"),
		(_unpacked, "is an unpacked struct"),
		(_phantom, "is phantom"),
		(lambda s: setattr(s, "direction", ipxact.Direction.INOUT), "direction 'inout': only in"),
		(lambda s: setattr(s, "direction", None), "direction 'None': only in"),
		(_sub_port, "lists its sub-ports (subPorts)"),
		(_vector, "has vectors: give a struct's packed dimensions in its typeName"),
		(lambda s: setattr(s, "struct_port_type_defs", []), "has 0 structPortTypeDefs"),
		(_two_definitions, "has 2 structPortTypeDefs"),
		(_type_parameters, "has typeParameters"),
	],
)
def test_structured_port_rtlgen_cant_write_is_refused(linked, change, message):
	_struct_tx(linked)
	change(_top_port(linked, "uart_tx_o").structured)
	prefix = "top port 'uart_tx_o' of component "
	with pytest.raises(ValueError, match="^" + re.escape(prefix) + ".*" + re.escape(message)):
		_top_port_lines(linked)


@pytest.mark.parametrize(
	"type_name",
	["pad_pkg::gpio_t[N-1:0]", "a::b::c", "pad_pkg::gpio_t[3]", "gpio_t[3:0]x", "", None, "1t"],
)
def test_type_name_of_another_form_is_refused(linked, type_name):
	_struct_tx(linked)
	_top_port(linked, "uart_tx_o").structured.struct_port_type_defs[0].type_name = type_name
	with pytest.raises(ValueError, match=f"has typeName '{re.escape((type_name or '').strip())}'"):
		_top_port_lines(linked)


def test_instance_port_rtlgen_cant_write_is_refused(linked):
	_struct_tx(linked)
	_port(linked, "uart", "tx_o").structured.struct_type = "union"
	with pytest.raises(ValueError, match="port 'tx_o' of instance 'uart' is a structured port of"):
		_instance_lines(linked)


# Decision 2: declared without 'wire', connected whole to the top port, open outputs left open.

def test_structured_port_is_connected_to_its_top_port(linked):
	_struct_tx(linked)
	lines = _instance_lines(linked)
	assert "    .tx_o(uart_tx_o)" in lines
	nets, ports = _ad_hoc_nets(linked)
	assert ports["uart"]["tx_o"] == {None: "uart_tx_o"}
	assert "uart_tx_o" not in [net for net, width in nets]


def test_structured_input_is_connected_to_its_top_input(linked):
	_struct(_port(linked, "uart", "rx_i"))
	_struct(_top_port(linked, "uart_rx_i"))
	assert "    .rx_i(uart_rx_i)" in _instance_lines(linked)


def test_module_with_structured_ports(linked):
	_struct_tx(linked, "pad_pkg::gpio_t[0:0]", "pad_pkg::gpio_t")
	text = _module_text(linked, "soc_a")
	assert "  output pad_pkg::gpio_t uart_tx_o,\n" in text
	assert "    .tx_o(uart_tx_o)" in text
	assert "wire pad_pkg" not in text


def test_open_structured_output_is_left_open(linked):
	_add_port(linked, "uart", "pads_o", OUT)
	assert "    .pads_o()" in _instance_lines(linked)


def test_open_structured_input_is_refused(linked):
	_add_port(linked, "uart", "pads_i", IN)
	message = (
		"port 'pads_i' of instance 'uart' is an input that no connection reaches, so it would "
		"float: connect it$"
	)
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


def test_open_structured_port_rtlgen_cant_write_is_refused(linked):
	_add_port(linked, "uart", "pads_o", OUT).structured.packed = False
	with pytest.raises(ValueError, match="port 'pads_o' of instance 'uart' is an unpacked struct"):
		_instance_lines(linked)


def test_open_structured_array_is_refused(linked):
	_add_port(linked, "uart", "pads_o", OUT).arrays = ["one"]
	with pytest.raises(ValueError, match="port 'pads_o' of instance 'uart' is an array"):
		_instance_lines(linked)


def test_structured_net_between_instances_is_refused(linked):
	_struct(_port(linked, "uart", "irq_o"))
	_struct(_port(linked, "cpu", "irq_i"))
	message = (
		f"ad hoc connection '{IRQ}' joins port 'irq_o' of instance 'uart', port 'irq_i' of "
		"instance 'cpu': structured ports are joined only one instance port with one top port"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


# Decision 3: the same type and packed dimensions, one-element ones aside.

@pytest.mark.parametrize(
	"inner, outer",
	[
		("pad_pkg::gpio_t[0:0]", "pad_pkg::gpio_t"),
		("pad_pkg::gpio_t", "pad_pkg::gpio_t[3:3]"),
		("pad_pkg::gpio_t[7:0]", "pad_pkg::gpio_t[8:1]"),
		("pad_pkg::gpio_t[0:7]", "pad_pkg::gpio_t[1:8]"),
		("pad_pkg::gpio_t[7:0][0:0]", "pad_pkg::gpio_t[0:0][7:0]"),
		("pad_pkg::gpio_t[7:0]", "pad_pkg::gpio_t [ 7:0 ]"),
	],
)
def test_ports_with_the_same_bits_join(linked, inner, outer):
	_struct_tx(linked, inner, outer)
	assert "    .tx_o(uart_tx_o)" in _instance_lines(linked)


@pytest.mark.parametrize(
	"inner, outer",
	[
		("pad_pkg::gpio_t[7:0]", "pad_pkg::gpio_t[0:7]"),
		("pad_pkg::gpio_t[7:0]", "pad_pkg::gpio_t[3:0]"),
		("pad_pkg::gpio_t[1:0][3:0]", "pad_pkg::gpio_t[3:0][1:0]"),
		("pad_pkg::gpio_t", "pad_pkg::slvs_t"),
		("gpio_t", "pad_pkg::gpio_t"),
		("pad_pkg::gpio_t", "pad_pkg::gpio_t[1:0]"),
	],
)
def test_ports_that_may_differ_are_refused(linked, inner, outer):
	_struct_tx(linked, inner, outer)
	message = (
		f"ad hoc connection '{TX}' joins port 'tx_o' of instance 'uart' ({inner}) with top port "
		f"'uart_tx_o' ({outer}): structured ports join only with the same type"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


@pytest.mark.parametrize("structured", ["instance", "top"])
def test_structured_port_with_a_wire_port_is_refused(linked, structured):
	if structured == "instance":
		_struct(_port(linked, "uart", "tx_o"))
		other = "top port 'uart_tx_o'"
	else:
		_struct(_top_port(linked, "uart_tx_o"))
		other = "port 'tx_o' of instance 'uart'"
	message = f"ad hoc connection '{TX}' joins a structured port with {other}, which is not one"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


# Decision 4: anything else on a structured port is refused.

def test_tie_on_a_structured_port_is_refused(linked):
	_struct(_port(linked, "uart", "rx_i"))
	_struct(_top_port(linked, "uart_rx_i"))
	connection = next(a for a in linked.design.ad_hoc_connections if a.name == RX)
	connection.tied_value = ipxact.Expression(value="0")
	message = f"ad hoc connection '{RX}' ties port 'rx_i' of instance 'uart', a structured port"
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


def test_tied_connection_reaching_only_a_structured_top_port_is_refused(linked):
	_struct_tx(linked)
	connection = next(a for a in linked.design.ad_hoc_connections if a.name == TX)
	connection.tied_value = ipxact.Expression(value="open")
	linked.ad_hoc_connections[TX] = []
	message = f"ad hoc connection '{TX}' ties top port 'uart_tx_o', a structured port"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


@pytest.mark.parametrize("end", ["instance", "top"])
def test_part_select_on_a_structured_port_is_refused(linked, end):
	_struct_tx(linked)
	if end == "instance":
		source = linked.ad_hoc_connections[TX][0].source
		where = "port 'tx_o' of instance 'uart'"
	else:
		source = linked.ad_hoc_external_ports[TX][0].source
		where = "top port 'uart_tx_o'"
	source.part_select = ipxact.PartSelect(
		range=ipxact.Range(left=ipxact.Expression(value="0"), right=ipxact.Expression(value="0"))
	)
	message = f"ad hoc connection '{TX}' takes part of {where}, a structured port"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


@pytest.mark.parametrize("end", ["instance", "top"])
def test_sub_port_of_a_structured_port_is_refused(linked, end):
	_struct_tx(linked)
	if end == "instance":
		source = linked.ad_hoc_connections[TX][0].source
		where = "port 'tx_o' of instance 'uart'"
	else:
		source = linked.ad_hoc_external_ports[TX][0].source
		where = "top port 'uart_tx_o'"
	source.sub_port_refs = ["pe"]
	message = f"ad hoc connection '{TX}' connects a sub-port of {where} (subPortReference)"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_structured_array_in_a_connection_is_refused(linked):
	_struct_tx(linked)
	_port(linked, "uart", "tx_o").arrays = ["one"]
	message = f"ad hoc connection '{TX}' connects port 'tx_o' of instance 'uart', which is an array"
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_illegal_structured_port_name_is_refused(linked):
	_struct_tx(linked)
	_port(linked, "uart", "tx_o").name = "2tx_o"
	with pytest.raises(ValueError, match="port name '2tx_o' of instance 'uart' is not a legal"):
		_ad_hoc_nets(linked)


def test_structured_port_in_two_connections_is_refused(linked):
	_struct_tx(linked)
	_struct(_port(linked, "uart", "rx_i"), direction=OUT)
	linked.ad_hoc_external_ports[RX] = list(linked.ad_hoc_external_ports[TX])
	message = (
		f"top port 'uart_tx_o', a structured port, is in ad hoc connections '{TX}' and '{RX}'"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_structured_fan_out_is_refused(linked):
	_struct_tx(linked)
	extra = _add_port(linked, "cpu", "pads_i", OUT)
	reference = linked.ad_hoc_connections[TX][0]
	linked.ad_hoc_connections[TX].append(
		dataclasses.replace(reference, instance=linked.instances["cpu"], port=extra)
	)
	message = (
		f"ad hoc connection '{TX}' joins port 'tx_o' of instance 'uart', port 'pads_i' of "
		"instance 'cpu', top port 'uart_tx_o'"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_structured_port_alone_in_a_connection_is_refused(linked):
	_struct_tx(linked)
	linked.ad_hoc_external_ports[TX] = []
	message = (
		f"ad hoc connection '{TX}' joins port 'tx_o' of instance 'uart': structured ports are "
		"joined only one instance port with one top port"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_structured_port_joined_to_two_top_ports_is_refused(linked):
	_struct_tx(linked)
	port = _struct(ipxact.Port(name="pads_o"), direction=OUT)
	linked.component.model.ports.append(port)
	external = linked.ad_hoc_external_ports[TX][0]
	linked.ad_hoc_external_ports[TX].append(dataclasses.replace(external, port=port))
	message = (
		f"ad hoc connection '{TX}' joins port 'tx_o' of instance 'uart', top port 'uart_tx_o', "
		"top port 'pads_o': structured ports are joined only one instance port with one top port"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_instance_output_on_a_top_input_is_refused(linked):
	_struct_tx(linked)
	_top_port(linked, "uart_tx_o").structured.direction = IN
	message = (
		f"ad hoc connection '{TX}' drives top input 'uart_tx_o' from instance output uart.tx_o"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_instance_input_on_a_top_output_is_refused(linked):
	_struct_tx(linked)
	_port(linked, "uart", "tx_o").structured.direction = IN
	message = (
		f"ad hoc connection '{TX}' reaches top output 'uart_tx_o', but no output drives it: "
		"uart.tx_o is an input"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_structured_top_output_nothing_drives_is_refused(linked):
	port = ipxact.Port(name="pads_o")
	_struct(port, direction=OUT)
	linked.component.model.ports.append(port)
	message = (
		"top output 'pads_o' of component .* is not reached by any connection, so nothing drives "
		"it: connect it$"
	)
	with pytest.raises(ValueError, match=message):
		_ad_hoc_nets(linked)


def test_structured_top_input_nothing_reads_is_accepted(linked):
	port = ipxact.Port(name="pads_i")
	_struct(port, direction=IN)
	linked.component.model.ports.append(port)
	_ad_hoc_nets(linked)
	assert "  input pad_pkg::gpio_t pads_i" in _top_port_lines(linked)


def test_bus_port_map_to_a_structured_port_is_refused(linked):
	ports = linked.instances["uart"].component.model.ports
	_struct(next(p for p in ports if p.name == "paddr_i"))
	message = (
		"port 'paddr_i', which is not a wire port: a port map to a transactional or structured"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_bus_nets(linked)
