import ipxact
import pytest

from conftest import EXPECTED_SOC_A, xactflow_errors
from rtlgen import RtlExporter, _ad_hoc_nets, _top_port_lines


def _top_port(linked, port_name):
	"""A port of the containing component."""
	return next(p for p in linked.component.model.ports if p.name == port_name)


def _vector(left, right):
	return ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))


def test_top_ports_in_component_order(linked):  # the header lines of EXPECTED_SOC_A
	header = EXPECTED_SOC_A.split("module soc_a (\n", 1)[1].split("\n);\n", 1)[0]
	assert _top_port_lines(linked) == header.split(",\n")


def test_phantom_top_port_is_left_out(linked):
	_top_port(linked, "clk_i").wire.direction = ipxact.Direction.PHANTOM
	lines = _top_port_lines(linked)
	assert len(lines) == 11
	assert not any(line.endswith(" clk_i") for line in lines)


def test_phantom_top_port_named_like_an_instance_is_accepted(linked):
	port = _top_port(linked, "clk_i")
	port.wire.direction = ipxact.Direction.PHANTOM
	port.name = "cpu"
	assert len(_top_port_lines(linked)) == 11


@pytest.mark.parametrize("left, right", [("16", "1"), ("0", "15")])
def test_top_port_range_keeps_its_bounds(linked, left, right):
	_top_port(linked, "gpio_i").wire.vectors = [_vector(left, right)]
	assert f"  input  logic [{left}:{right}] gpio_i" in _top_port_lines(linked)


def test_non_wire_top_port_is_refused(linked):
	_top_port(linked, "clk_i").wire = None
	with pytest.raises(ValueError, match="not a wire port"):
		_top_port_lines(linked)


def test_top_port_array_is_refused(linked):
	_top_port(linked, "clk_i").arrays = [
		ipxact.ArrayBound(left=ipxact.Expression(value="3"), right=ipxact.Expression(value="0"))
	]
	with pytest.raises(ValueError, match="an array"):
		_top_port_lines(linked)


def test_top_port_with_several_vectors_is_refused(linked):
	_top_port(linked, "gpio_i").wire.vectors.append(_vector("3", "0"))
	with pytest.raises(ValueError, match="2 vectors"):
		_top_port_lines(linked)


def test_top_port_name_that_is_not_an_identifier_is_refused(linked):
	_top_port(linked, "clk_i").name = "clk i"
	with pytest.raises(ValueError, match="not a legal SystemVerilog identifier"):
		_top_port_lines(linked)


def test_top_port_named_like_an_instance_is_refused(linked):
	_top_port(linked, "clk_i").name = "cpu"
	with pytest.raises(ValueError, match="same name as an instance"):
		_top_port_lines(linked)


def test_module_without_ports_has_no_parentheses(library, linked, tmp_path):
	linked.component.model.ports = []
	for connection in linked.design.ad_hoc_connections:
		if connection.external_port_references:  # the instance ports it reaches would be open
			for reference in linked.ad_hoc_connections[connection.name]:
				ports = reference.instance.component.model.ports
				ports[:] = [port for port in ports if port.name != reference.port.name]
	linked.design.ad_hoc_connections = [
		a for a in linked.design.ad_hoc_connections if not a.external_port_references
	]
	RtlExporter().export(library, tmp_path)
	assert "\nmodule soc_a;\n\n  // " in (tmp_path / "soc_a.sv").read_text()  # D51


def test_top_port_of_the_opposite_bit_order_is_refused(linked):
	_top_port(linked, "gpio_i").wire.vectors = [_vector("0", "15")]
	with pytest.raises(ValueError, match="opposite bit orders .*top port gpio_i \\[0:15\\]"):
		_ad_hoc_nets(linked)


def test_top_port_of_another_width_is_xactflows(linked):  # SCR 6.24, from XactFlow 0.5.1 (D42)
	_top_port(linked, "gpio_i").wire.vectors = [_vector("7", "0")]
	assert "SCR 6.24" in xactflow_errors(linked)


def test_top_port_with_other_bound_of_the_same_width_is_accepted(linked):
	_top_port(linked, "gpio_i").wire.vectors = [_vector("16", "1")]
	assert _ad_hoc_nets(linked)[1]["gpio"]["gpio_i"] == {None: "gpio_i"}


# The type of a top wire port: logic or wire, from its wireTypeDef, logic without one (D46).

def _type_defs(port, *type_names):
	port.wire.wire_type_defs = [ipxact.WireTypeDef(type_name=name) for name in type_names]


def test_top_port_without_wire_type_def_is_logic(linked):  # the example gives none
	lines = _top_port_lines(linked)
	assert lines[0] == "  input  logic clk_i"
	assert all(" logic " in line for line in lines)


@pytest.mark.parametrize(
	"type_name, wire_type",
	[
		("logic", "logic"),
		("wire", "wire"),
		(" wire ", "wire"),
		("pkg::state_e", "logic"),  # a typedef: not written yet
		(None, "logic"),  # a wireTypeDef with no typeName
	],
)
def test_top_port_type_from_its_wire_type_def(linked, type_name, wire_type):
	_type_defs(_top_port(linked, "gpio_o"), type_name)
	assert f"  output {wire_type} [15:0] gpio_o" in _top_port_lines(linked)


def test_top_port_type_from_its_first_wire_type_def(linked):
	_type_defs(_top_port(linked, "gpio_o"), "wire", "logic")
	assert "  output wire [15:0] gpio_o" in _top_port_lines(linked)


def test_wire_type_def_view_refs_are_not_checked(linked):
	_top_port(linked, "gpio_o").wire.wire_type_defs = [
		ipxact.WireTypeDef(type_name="wire", view_refs=[ipxact.TextValue(value="other")])
	]
	assert "  output wire [15:0] gpio_o" in _top_port_lines(linked)


@pytest.mark.parametrize("type_names", [(), ("logic",)])
def test_inout_top_port_is_a_wire(linked, type_names):  # an inout must be a net
	port = _top_port(linked, "gpio_o")
	port.wire.direction = ipxact.Direction.INOUT
	_type_defs(port, *type_names)
	assert "  inout  wire [15:0] gpio_o" in _top_port_lines(linked)
