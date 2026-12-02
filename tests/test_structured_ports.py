"""Step 9b: structured ports, as Triglav has them: a packed struct named by its typeName alone,
joined whole by an ad hoc connection to a top port of the same type; the structured nets between
instances; and unpacked structs and subPorts, as XactFlow-sv 0.4.1 writes them. Each case turns
ports of the linked example into such ports."""
import dataclasses
import re

import ipxact
import pytest
import xactflow

from conftest import xactflow_errors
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


def _add_connection(linked, name, *ends):
	"""Add an ad hoc connection name joining instance ports, each (instance, port name)."""
	linked.design.ad_hoc_connections.append(ipxact.AdHocConnection(
		name=name,
		internal_port_references=[
			ipxact.InternalPortReference(component_instance_ref=instance, port_ref=port)
			for instance, port in ends
		],
	))
	template = linked.ad_hoc_connections[TX][0]
	linked.ad_hoc_connections[name] = [
		dataclasses.replace(
			template, instance=linked.instances[instance], port=_port(linked, instance, port),
			source=ipxact.InternalPortReference(component_instance_ref=instance, port_ref=port),
		)
		for instance, port in ends
	]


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


def _unpacked_with_dimensions(structured):
	structured.packed = False
	structured.struct_port_type_defs[0].type_name = "pad_pkg::gpio_t[1:0]"


def _phantom(structured):
	structured.phantom = True


def _vector(left="3", right="0"):
	return ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))


def _dimensions_twice(structured):
	structured.struct_port_type_defs[0].type_name = "pad_pkg::gpio_t[1:0]"
	structured.vectors = [_vector()]


def _two_definitions(structured):
	structured.struct_port_type_defs.append(ipxact.StructPortTypeDef(type_name="pad_pkg::b_t"))


def _type_parameters(structured):
	structured.struct_port_type_defs[0].type_parameters = ["WIDTH"]


@pytest.mark.parametrize(
	"change, message",
	[
		(lambda s: setattr(s, "struct_type", "union"), "of kind 'union': only struct"),
		(lambda s: setattr(s, "struct_type", "interface"), "of kind 'interface': only struct"),
		(_unpacked_with_dimensions, "is an unpacked struct with typeName 'pad_pkg::gpio_t[1:0]'"),
		(_phantom, "is phantom"),
		(lambda s: setattr(s, "direction", ipxact.Direction.INOUT), "direction 'inout': only in"),
		(lambda s: setattr(s, "direction", None), "direction 'None': only in"),
		(_dimensions_twice, "has packed dimensions both in its typeName 'pad_pkg::gpio_t[1:0]'"),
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
	_add_port(linked, "uart", "pads_o", OUT).structured.struct_type = "union"
	message = "port 'pads_o' of instance 'uart' is a structured port of kind 'union'"
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


def test_open_structured_array_is_refused(linked):
	_add_port(linked, "uart", "pads_o", OUT).arrays = ["one"]
	with pytest.raises(ValueError, match="port 'pads_o' of instance 'uart' is an array"):
		_instance_lines(linked)


def test_structured_net_between_instances(linked):  # structured nets decision 1
	_struct(_port(linked, "uart", "irq_o"))
	_struct(_port(linked, "cpu", "irq_i"))
	nets, ports = _ad_hoc_nets(linked)
	assert (IRQ, "pad_pkg::gpio_t") in nets
	assert ports["uart"]["irq_o"] == {None: IRQ} and ports["cpu"]["irq_i"] == {None: IRQ}
	text = _module_text(linked, "soc_a")
	assert f"  pad_pkg::gpio_t {IRQ};\n" in text and f"wire pad_pkg" not in text
	assert f"    .irq_o({IRQ})" in text and f"    .irq_i({IRQ})" in text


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


def test_connections_sharing_a_port_are_one_net(linked):  # here with two drivers
	_struct_tx(linked)
	_struct(_port(linked, "uart", "rx_i"), direction=OUT)
	linked.ad_hoc_external_ports[RX] = list(linked.ad_hoc_external_ports[TX])
	_, ports = _ad_hoc_nets(linked)
	assert ports["uart"]["tx_o"] == ports["uart"]["rx_i"] == {None: "uart_tx_o"}
	assert "SCR 6.9" in xactflow_errors(linked)  # two drivers: XactFlow's, from 0.5.1 (D42)


@pytest.mark.parametrize("direction, readers", [(IN, ["cpu"]), (OUT, None)])
def test_structured_fan_out(linked, direction, readers):  # one connection with three ports
	_struct_tx(linked)
	extra = _add_port(linked, "cpu", "pads_i", direction)
	reference = linked.ad_hoc_connections[TX][0]
	linked.ad_hoc_connections[TX].append(
		dataclasses.replace(reference, instance=linked.instances["cpu"], port=extra)
	)
	if readers:  # the net reaches top output uart_tx_o, so it is that port (D15)
		assert "    .pads_i(uart_tx_o)" in _instance_lines(linked)
	else:  # two drivers: XactFlow's, from 0.5.1 (D42)
		assert "SCR 6.9" in xactflow_errors(linked)


def test_structured_output_alone_in_a_connection_is_a_net(linked):  # as D9 for wire ports
	_struct_tx(linked)
	_add_port(linked, "uart", "pads_o", OUT)
	_add_connection(linked, "lone", ("uart", "pads_o"))
	nets, ports = _ad_hoc_nets(linked)
	assert ("lone", "pad_pkg::gpio_t") in nets and ports["uart"]["pads_o"] == {None: "lone"}


def test_structured_port_joined_to_two_top_ports_is_refused(linked):
	_struct_tx(linked)
	port = _struct(ipxact.Port(name="pads_o"), direction=OUT)
	linked.component.model.ports.append(port)
	external = linked.ad_hoc_external_ports[TX][0]
	linked.ad_hoc_external_ports[TX].append(dataclasses.replace(external, port=port))
	message = (
		f"the net of ad hoc connection '{TX}' joins top ports 'uart_tx_o', 'pads_o': a net "
		"between top ports is not supported yet"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_instance_output_on_a_top_input_is_xactflows(linked):  # two drivers: SCR 6.9 (D42)
	_struct_tx(linked)
	_top_port(linked, "uart_tx_o").structured.direction = IN
	assert "SCR 6.9" in xactflow_errors(linked)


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


# Structured nets, decision 2: packed dimensions in vectors, as XactFlow-sv writes them.

@pytest.mark.parametrize(
	"vectors, written",
	[
		([("7", "0")], "pad_pkg::gpio_t [7:0]"),
		([("7", "0"), ("0", "1")], "pad_pkg::gpio_t [7:0][0:1]"),
	],
)
def test_top_port_with_vectors_is_declared_with_them(linked, vectors, written):
	_struct_tx(linked, "pad_pkg::gpio_t" + "".join(f"[{l}:{r}]" for l, r in vectors))
	_top_port(linked, "uart_tx_o").structured.vectors = [_vector(l, r) for l, r in vectors]
	assert f"  output {written} uart_tx_o" in _top_port_lines(linked)


@pytest.mark.parametrize(
	"left, right, joins",
	[("BAUDRATE/1200-1", "0", True), ("BAUDRATE/2400-1", "0", False)],  # BAUDRATE is 9600 here
)
def test_vectors_are_worked_out_with_the_instances_parameters(linked, left, right, joins):
	_struct_tx(linked, "pad_pkg::gpio_t", "pad_pkg::gpio_t[7:0]")
	_port(linked, "uart", "tx_o").structured.vectors = [_vector(left, right)]
	if joins:
		assert "    .tx_o(uart_tx_o)" in _instance_lines(linked)
	else:
		message = "(pad_pkg::gpio_t [3:0]) with top port 'uart_tx_o' (pad_pkg::gpio_t[7:0])"
		with pytest.raises(ValueError, match=re.escape(message)):
			_ad_hoc_nets(linked)


def test_vectors_that_cannot_be_worked_out_are_refused(linked):
	_struct_tx(linked)
	_top_port(linked, "uart_tx_o").structured.vectors = [_vector("NOPE", "0")]
	message = "top port 'uart_tx_o' of component example.org:design:soc_a.component:1.0, vector 0: "
	with pytest.raises(ValueError, match=re.escape(message + "the left bound of its range, NOPE")):
		_top_port_lines(linked)


@pytest.mark.parametrize("left, written", [("BAUDRATE/1200-1", None), ("WIDTH", "vector 0")])
def test_open_structured_output_with_vectors(linked, left, written):
	_add_port(linked, "uart", "pads_o", OUT).structured.vectors = [_vector(left, "0")]
	if written is None:
		assert "    .pads_o()" in _instance_lines(linked)  # left open, as without vectors
	else:  # the open port's vectors are worked out too: WIDTH is no parameter of uart
		message = f"port 'pads_o' of instance 'uart', {written}"
		with pytest.raises(ValueError, match=re.escape(message)):
			_instance_lines(linked)


# Structured nets, decisions 1 and 3: nets between instances, one output and any number of inputs.

def _pads(linked, inputs=("cpu",), output="uart", type_name="pad_pkg::gpio_t"):
	"""Give output a structured output pads_o and each of inputs a structured input pads_i."""
	_struct(_add_port(linked, output, "pads_o", OUT), type_name)
	for instance in inputs:
		_add_port(linked, instance, "pads_i", IN)


def test_fan_out_through_connections_that_share_the_output(linked):  # as archidesc writes it
	_pads(linked, inputs=("cpu", "gpio"))
	_add_connection(linked, "to_cpu", ("uart", "pads_o"), ("cpu", "pads_i"))
	_add_connection(linked, "to_gpio", ("uart", "pads_o"), ("gpio", "pads_i"))
	nets, ports = _ad_hoc_nets(linked)
	assert ("to_cpu", "pad_pkg::gpio_t") in nets and "to_gpio" not in dict(nets)  # one net
	assert ports["uart"]["pads_o"] == {None: "to_cpu"}
	assert ports["cpu"]["pads_i"] == ports["gpio"]["pads_i"] == {None: "to_cpu"}


def test_net_is_declared_with_its_drivers_type(linked):
	_pads(linked, type_name="pad_pkg::gpio_t[0:0]")  # the input says gpio_t: the same bits
	_add_connection(linked, "c", ("cpu", "pads_i"), ("uart", "pads_o"))  # the input first
	assert "  pad_pkg::gpio_t[0:0] c;\n" in _module_text(linked, "soc_a")


def test_net_with_vectors_is_declared_with_them(linked):  # with step s1
	_pads(linked)
	_port(linked, "uart", "pads_o").structured.vectors = [_vector("7", "0")]
	_port(linked, "cpu", "pads_i").structured.struct_port_type_defs[0].type_name = (
		"pad_pkg::gpio_t[7:0]"
	)
	_add_connection(linked, "c", ("uart", "pads_o"), ("cpu", "pads_i"))
	assert "  pad_pkg::gpio_t [7:0] c;\n" in _module_text(linked, "soc_a")


def test_net_driven_by_a_top_input_is_that_port(linked):
	_struct(_port(linked, "uart", "rx_i"))
	_struct(_top_port(linked, "uart_rx_i"))
	_add_port(linked, "cpu", "pads_i", IN)
	_add_connection(linked, "c", ("uart", "rx_i"), ("cpu", "pads_i"))
	lines = _instance_lines(linked)
	assert "    .rx_i(uart_rx_i)" in lines and "    .pads_i(uart_rx_i)" in lines


def test_net_without_a_driver_is_refused(linked):
	_pads(linked)
	_port(linked, "uart", "pads_o").structured.direction = IN
	_add_connection(linked, "c", ("uart", "pads_o"), ("cpu", "pads_i"))
	message = (
		"the net of ad hoc connection 'c' has no driver: uart.pads_o, cpu.pads_i are all inputs, "
		"and one output must drive it"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_net_with_two_drivers_is_xactflows(linked):  # SCR 6.9, from XactFlow 0.5.1 (D42)
	_pads(linked)
	_port(linked, "cpu", "pads_i").structured.direction = OUT
	_add_connection(linked, "c", ("uart", "pads_o"), ("cpu", "pads_i"))
	assert "SCR 6.9" in xactflow_errors(linked)


def test_net_of_different_types_is_refused(linked):
	_pads(linked)
	_port(linked, "cpu", "pads_i").structured.struct_port_type_defs[0].type_name = "pad_pkg::b_t"
	_add_connection(linked, "c", ("uart", "pads_o"), ("cpu", "pads_i"))
	message = (
		"ad hoc connection 'c' joins port 'pads_o' of instance 'uart' (pad_pkg::gpio_t) with port "
		"'pads_i' of instance 'cpu' (pad_pkg::b_t): structured ports join only with the same type"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


@pytest.mark.parametrize(
	"name, message",
	[
		("uart_tx_o", "ad hoc connection 'uart_tx_o' has the same name as a top port"),
		("uart", "ad hoc connection 'uart' has the same name as an instance"),
		("2c", "ad hoc connection name '2c' in design"),
	],
)
def test_net_name_rtlgen_cant_write_is_refused(linked, name, message):
	_pads(linked)
	_add_connection(linked, name, ("uart", "pads_o"), ("cpu", "pads_i"))
	with pytest.raises(ValueError, match=re.escape(message)):
		_ad_hoc_nets(linked)


def test_net_name_taken_by_a_bus_net_is_refused(linked):
	_pads(linked)
	_add_connection(linked, "bus_to_uart_PADDR", ("uart", "pads_o"), ("cpu", "pads_i"))
	message = "bus net 'bus_to_uart_PADDR' of interconnection 'bus_to_uart' has the same name as"
	with pytest.raises(ValueError, match=re.escape(message + " ad hoc net 'bus_to_uart_PADDR'")):
		_bus_nets(linked)


# Unpacked structs, decision 1: as packed ones, their types compared by XactFlow (SCR 6.50).

def _unpack(*ports):
	for port in ports:
		port.structured.packed = False


def test_unpacked_top_port_is_declared_with_its_type(linked):
	_struct_tx(linked)
	_unpack(_port(linked, "uart", "tx_o"), _top_port(linked, "uart_tx_o"))
	assert "  output pad_pkg::gpio_t uart_tx_o" in _top_port_lines(linked)
	assert "    .tx_o(uart_tx_o)" in _instance_lines(linked)


def test_unpacked_net_between_instances(linked):
	_pads(linked, inputs=("cpu", "gpio"))
	ends = [("uart", "pads_o"), ("cpu", "pads_i"), ("gpio", "pads_i")]
	_unpack(*(_port(linked, *end) for end in ends))
	_add_connection(linked, "to_cpu", ("uart", "pads_o"), ("cpu", "pads_i"))
	_add_connection(linked, "to_gpio", ("uart", "pads_o"), ("gpio", "pads_i"))
	assert "  pad_pkg::gpio_t to_cpu;\n" in _module_text(linked, "soc_a")
	_, ports = _ad_hoc_nets(linked)
	assert ports["uart"]["pads_o"] == ports["cpu"]["pads_i"] == {None: "to_cpu"}
	assert ports["gpio"]["pads_i"] == {None: "to_cpu"}
	assert not xactflow_errors(linked)


def test_open_unpacked_output_is_left_open(linked):
	_unpack(_add_port(linked, "uart", "pads_o", OUT))
	assert "    .pads_o()" in _instance_lines(linked)


@pytest.mark.parametrize(
	"inner, inner_packed",
	[
		("pad_pkg::slvs_t", False),  # d): two unpacked types
		("gpio_t", False),  # d): the same type written differently, as typeName is compared
		("pad_pkg::gpio_t", True),  # neither c) nor d): packed and unpacked
	],
)
def test_unpacked_ports_that_differ_are_xactflows(linked, inner, inner_packed):  # SCR 6.50
	_struct_tx(linked, inner, "pad_pkg::gpio_t")
	_port(linked, "uart", "tx_o").structured.packed = inner_packed
	_unpack(_top_port(linked, "uart_tx_o"))
	assert "    .tx_o(uart_tx_o)" in _instance_lines(linked)  # rtlgen leaves it to XactFlow
	assert "SCR 6.50" in xactflow_errors(linked)


def test_unpacked_struct_with_vectors_is_xactflows(linked):  # SCR 6.58, a library check
	_struct_tx(linked)
	port = _top_port(linked, "uart_tx_o")
	_unpack(port)
	port.structured.vectors = [_vector("7", "0")]
	assert "SCR 6.58" in {d.rule_id for d in xactflow.SCR.run_single_doc_checks(linked.component)}


# Unpacked structs, decision 2: subPorts, the struct's fields, are not needed to write a port.

def _fields(port):
	"""Give a structured port the subPorts XactFlow-sv 0.4.1 writes for a resolved type: a wire
	field and a nested struct, both with the port's direction."""
	direction = port.structured.direction
	port.structured.sub_ports = [
		ipxact.SubPort(name="valid", wire=ipxact.WirePort(direction=direction)),
		ipxact.SubPort(name="inner", structured=ipxact.StructuredPort(
			struct_type="struct", direction=direction, packed=port.structured.packed,
			struct_port_type_defs=[ipxact.StructPortTypeDef(type_name="pad_pkg::inner_t")],
			sub_ports=[ipxact.SubPort(name="data", wire=ipxact.WirePort(
				direction=direction, vectors=[_vector("31", "0")],
			))],
		)),
	]


@pytest.mark.parametrize("packed", [True, False])
def test_struct_with_sub_ports_is_written_by_its_type(linked, packed):
	_pads(linked)
	for instance, name in [("uart", "pads_o"), ("cpu", "pads_i")]:
		port = _port(linked, instance, name)
		port.structured.packed = packed
		if instance == "uart":  # one end only: the other, without them, still joins
			_fields(port)
	_add_connection(linked, "c", ("uart", "pads_o"), ("cpu", "pads_i"))
	assert "  pad_pkg::gpio_t c;\n" in _module_text(linked, "soc_a")

