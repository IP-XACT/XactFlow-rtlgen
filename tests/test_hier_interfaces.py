"""Step 8c: interconnections that reach a bus interface of the top through a hierInterface. Each
case turns the example's bus_to_uart into one: uart's apb target is exported through a new
target bus interface of soc_a, also named apb, which maps each logical port to a new top port
apb_<uart's port>. bus's m0 is then left unconnected, so its inputs are tied to 0."""
import copy
import dataclasses
import re

import ipxact
import pytest
import xactflow

from rtlgen import RtlExporter, _assign_lines, _bus_nets, _instance_lines

SOC = ipxact.VLNV("example.org", "design", "soc_a.component", "1.0")
UART = ipxact.VLNV("example.org", "ip", "uart", "1.0")
BUS = ipxact.VLNV("example.org", "ip", "apb_interconnect", "1.0")


def _design(library):
	return next(library.targets(ipxact.Design))


def _top(library):
	return library.get_component(SOC)


def _top_port(library, name):
	return next(port for port in _top(library).model.ports if port.name == name)


def _top_bus(library):
	return next(b for b in _top(library).bus_interfaces if b.name == "apb")


def _set_range(port, left, right):
	port.wire.vectors = [
		ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))
	]


def _select(left, right):
	return ipxact.PartSelect(
		range=ipxact.Range(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))
	)


def _export_uart(library):
	"""Turn bus_to_uart into uart's apb exported through the top's bus interface apb."""
	uart = library.get_component(UART)
	uart_apb = uart.bus_interfaces[0]
	uart_ports = {port.name: port for port in uart.model.ports}
	top = _top(library)
	port_maps = []
	for uart_map in uart_apb.abstraction_types[0].port_maps:
		port = copy.deepcopy(uart_ports[uart_map.physical_port])
		port.name = f"apb_{port.name}"
		top.model.ports.append(port)
		port_maps.append(
			ipxact.PortMap(logical_port=uart_map.logical_port, physical_port=port.name)
		)
	top.bus_interfaces.append(ipxact.BusInterface(
		name="apb",
		bus_type=copy.deepcopy(uart_apb.bus_type),
		mode=ipxact.InterfaceMode.TARGET,
		target=ipxact.TargetInterface(),
		abstraction_types=[ipxact.AbstractionType(
			abstraction_ref=copy.deepcopy(uart_apb.abstraction_types[0].abstraction_ref),
			port_maps=port_maps,
		)],
	))
	interconnection = next(i for i in _design(library).interconnections if i.name == "bus_to_uart")
	interconnection.active_interface = ipxact.ActiveInterface(
		component_instance_ref="uart", bus_ref="apb"
	)
	interconnection.other_active_interfaces = []
	interconnection.hier_interfaces = [ipxact.HierInterface(bus_ref="apb")]
	for port in ("m0_pready_i", "m0_prdata_i", "m0_pslverr_i"):
		_design(library).ad_hoc_connections.append(ipxact.AdHocConnection(
			name=f"tie_{port}",
			tied_value=ipxact.Expression(value="0"),
			internal_port_references=[
				ipxact.InternalPortReference(component_instance_ref="bus", port_ref=port)
			],
		))
	return library


def _link(library):
	return xactflow.link(_design(library), library)


def _unmap(bus_interface, logical):
	port_maps = bus_interface.abstraction_types[0].port_maps
	port_maps[:] = [m for m in port_maps if m.logical_port != logical]


def _default(library, logical, value):
	"""Give a logical port of the APB abstraction definition a default value."""
	reference = _top_bus(library).abstraction_types[0].abstraction_ref
	definition = library.get_abstraction_definition(reference.vlnv)
	port = next(p for p in definition.ports if p.logical_name == logical)
	port.wire.default_value = ipxact.Expression(value=value)


def _refused(library, message, check=_bus_nets):
	with pytest.raises(ValueError, match=re.escape(message)):
		check(_link(library))


# Decision 1: each instance port goes straight to the top port that carries its logical bits.

def test_export_wires_the_instance_to_the_top_ports(library, tmp_path):
	RtlExporter().export(_export_uart(library), tmp_path)
	text = (tmp_path / "soc_a.sv").read_text()
	assert "  input wire [31:0] apb_paddr_i,\n" in text and "  output wire apb_pslverr_o" in text
	assert "    .paddr_i(apb_paddr_i),\n" in text and "    .prdata_o(apb_prdata_o),\n" in text
	assert "bus_to_uart" not in text  # no bus net, no group comment
	assert "    .m0_paddr_o(),\n" in text and "    .m0_pready_i(1'b0),\n" in text


def test_top_port_map_with_a_part_select_is_a_slice(library):
	_export_uart(library)
	_set_range(_top_port(library, "apb_paddr_i"), "63", "0")  # bits [63:32] unused (D16)
	port_maps = _top_bus(library).abstraction_types[0].port_maps
	paddr = next(m for m in port_maps if m.logical_port == "PADDR")
	paddr.part_select = _select("31", "0")
	assert "    .paddr_i(apb_paddr_i[31:0]),\n" in _instance_lines(_link(library))


# Decision 2: one instance bus interface and one of the top, both initiators or both targets.

def test_top_bus_interface_of_another_mode_is_refused(library):
	_export_uart(library)
	top = _top_bus(library)
	top.mode = ipxact.InterfaceMode.INITIATOR
	top.target, top.initiator = None, ipxact.InitiatorInterface()
	_refused(library, "joins uart.apb (target) with bus interface 'apb' of the top (initiator)")


def test_two_top_bus_interfaces_are_refused(library):  # no broadcast
	_export_uart(library)
	interconnection = next(i for i in _design(library).interconnections if i.name == "bus_to_uart")
	second = copy.deepcopy(_top_bus(library))
	second.name = "apb2"
	_top(library).bus_interfaces.append(second)
	interconnection.hier_interfaces.append(ipxact.HierInterface(bus_ref="apb2"))
	_refused(library, "joins 1 instance bus interface(s) and 2 of the top")


def test_top_bus_interface_rtlgen_cant_wire_is_refused(library):  # checked as an instance's
	_export_uart(library)
	top = _top_bus(library)
	top.abstraction_types.append(copy.deepcopy(top.abstraction_types[0]))
	_refused(library, "bus interface 'apb' of the top component example.org:design:soc_a")


def test_top_port_map_rtlgen_cant_wire_is_refused(library):  # D20 item 4, on the top side
	_export_uart(library)
	_top_bus(library).abstraction_types[0].port_maps[0].invert = True
	_refused(library, "of the top component example.org:design:soc_a.component:1.0 in")


# Decision 3: directions, and bits only one side maps.

@pytest.mark.parametrize(
	"port, direction, message",
	[
		(
			"apb_prdata_o", ipxact.Direction.IN,
			"drives top input 'apb_prdata_o' from output 'prdata_o'",
		),
		("apb_paddr_i", ipxact.Direction.OUT, "joins top output 'apb_paddr_i' to input 'paddr_i'"),
	],
)
def test_directions_that_do_not_meet_are_refused(library, port, direction, message):
	_export_uart(library)
	_top_port(library, port).wire.direction = direction
	_refused(library, message)


def test_top_output_only_the_top_maps_takes_its_default(library):
	_export_uart(library)
	_unmap(library.get_component(UART).bus_interfaces[0], "PSLVERR")
	_default(library, "PSLVERR", "0")
	linked = _link(library)
	assert _assign_lines(linked) == "  assign apb_pslverr_o = 1'b0;\n\n"
	assert "    .pslverr_o(),\n" in _instance_lines(linked)  # mapped by neither side: step 7a


def test_top_output_takes_the_logical_bits_its_map_carries_of_the_default(library):
	_export_uart(library)  # the default slices, fix of 2026-12-02, decision 1
	_unmap(library.get_component(UART).bus_interfaces[0], "PRDATA")
	_default(library, "PRDATA", "32'h0000AB00")
	_set_range(_top_port(library, "apb_prdata_o"), "7", "0")
	prdata = next(
		m for m in _top_bus(library).abstraction_types[0].port_maps if m.logical_port == "PRDATA"
	)
	prdata.logical_range = ipxact.Range(
		left=ipxact.Expression(value="15"), right=ipxact.Expression(value="8")
	)
	assert "  assign apb_prdata_o = 8'hab;\n" in _assign_lines(_link(library))


@pytest.mark.parametrize("mode, written", [("target", None), ("initiator", "1'b0")])
def test_top_default_fits_the_width_for_the_top_interfaces_mode(library, mode, written):
	_export_uart(library)  # decision 2: the top's apb is a target
	_unmap(library.get_component(UART).bus_interfaces[0], "PSLVERR")
	_default(library, "PSLVERR", "2")
	reference = _top_bus(library).abstraction_types[0].abstraction_ref
	definition = library.get_abstraction_definition(reference.vlnv)
	wire = next(p for p in definition.ports if p.logical_name == "PSLVERR").wire
	constraints = getattr(wire, f"on_{mode}") or ipxact.WireModeConstraints()
	width = ipxact.Expression(value="1")
	setattr(wire, f"on_{mode}", dataclasses.replace(constraints, width=width))
	if written is None:
		_refused(library, "too big for logical port 'PSLVERR' (1 bit)", _assign_lines)
	else:
		assert _assign_lines(_link(library)) == f"  assign apb_pslverr_o = {written};\n\n"


def test_top_output_only_the_top_maps_with_no_default_is_refused(library):
	_export_uart(library)
	_unmap(library.get_component(UART).bus_interfaces[0], "PSLVERR")
	_refused(library, "so nothing drives its top output 'apb_pslverr_o'", _assign_lines)


def test_top_input_only_the_top_maps_is_unused(library):  # even with a default
	_export_uart(library)
	_unmap(library.get_component(UART).bus_interfaces[0], "PADDR")
	_default(library, "PADDR", "0")
	_design(library).ad_hoc_connections.append(ipxact.AdHocConnection(
		name="tie_paddr",
		tied_value=ipxact.Expression(value="0"),
		internal_port_references=[
			ipxact.InternalPortReference(component_instance_ref="uart", port_ref="paddr_i")
		],
	))
	assert _assign_lines(_link(library)) == ""


@pytest.mark.parametrize("default, written", [(None, None), ("32'h10", "32'h10")])
def test_instance_input_only_the_instance_maps_follows_step_7f(library, default, written):
	_export_uart(library)
	_unmap(_top_bus(library), "PADDR")  # apb_paddr_i is then an unused top input (D16)
	if default:
		_default(library, "PADDR", default)
		assert f"    .paddr_i({written}),\n" in _instance_lines(_link(library))
	else:
		message = "port 'paddr_i' of instance 'uart' is an input that no connection"
		_refused(library, message, _instance_lines)


def test_top_output_bits_only_the_top_maps_are_refused(library):
	_export_uart(library)
	_set_range(_top_port(library, "apb_prdata_o"), "63", "0")
	message = "top port 'apb_prdata_o', a top output, carries logical bits [63:32] of 'PRDATA'"
	_refused(library, message)


def test_instance_input_bits_the_top_does_not_map_are_refused(library):
	_export_uart(library)
	_set_range(_top_port(library, "apb_paddr_i"), "7", "0")
	message = "bits [31:8] of port 'paddr_i' of instance 'uart', an input, are reached by no"
	_refused(library, message, _instance_lines)


# Decision 4: a top port reached through a hierInterface and another way is refused.

def test_top_port_also_reached_ad_hoc_is_refused(library):
	_export_uart(library)
	_design(library).ad_hoc_connections.append(ipxact.AdHocConnection(
		name="tap",
		tied_value=ipxact.Expression(value="open"),
		external_port_references=[ipxact.ExternalPortReference(port_ref="apb_psel_i")],
	))
	message = "top port 'apb_psel_i' is reached through interconnection 'bus_to_uart' and by"
	_refused(library, message)
