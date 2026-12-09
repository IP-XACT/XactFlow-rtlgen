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
	assert f"  input wire [{left}:{right}] gpio_i" in _top_port_lines(linked)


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
	assert "\nmodule soc_a;\n" in (tmp_path / "soc_a.sv").read_text()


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


# The type of a top wire port: logic or wire, as the component gives it (D46).

def _top_view(linked):
	"""The one view of the example's top component, 'hierarchical', and its component
	instantiation, which names no language."""
	model = linked.component.model
	return model.views[0], model.component_instantiations[0]


def _type_def(port, type_name, *views):
	port.wire.wire_type_defs = [
		ipxact.WireTypeDef(
			type_name=type_name, view_refs=[ipxact.TextValue(value=view) for view in views]
		)
	]


@pytest.mark.parametrize(
	"language, wire_type",
	[
		("SystemVerilog", "logic"),
		("systemverilog", "logic"),
		("verilog", "wire"),
		("vhdl", "wire"),  # its default, std_logic, is not a SystemVerilog type
		(None, "wire"),  # no default without a language: the example, Triglav
	],
)
def test_top_port_type_defaults_to_the_language(linked, language, wire_type):
	_top_view(linked)[1].language = language
	lines = _top_port_lines(linked)
	assert lines[0] == f"  input {wire_type} clk_i"
	assert f"  output {wire_type} [15:0] gpio_o" in lines
	assert all(f" {wire_type} " in line for line in lines)


@pytest.mark.parametrize(
	"language, type_name, wire_type",
	[
		(None, "logic", "logic"),
		("systemverilog", "wire", "wire"),
		("systemverilog", " logic ", "logic"),
		("systemverilog", "pkg::state_e", "logic"),  # a typedef: the language's default
		(None, "pkg::state_e", "wire"),
		("systemverilog", None, "logic"),  # a wireTypeDef with no typeName
	],
)
def test_top_port_type_from_its_wire_type_def(linked, language, type_name, wire_type):
	_top_view(linked)[1].language = language
	_type_def(_top_port(linked, "gpio_o"), type_name)
	assert f"  output {wire_type} [15:0] gpio_o" in _top_port_lines(linked)


def test_top_port_type_from_the_wire_type_def_of_its_view(linked):
	port = _top_port(linked, "gpio_o")
	port.wire.wire_type_defs = [
		ipxact.WireTypeDef(type_name="wire", view_refs=[ipxact.TextValue(value="sim")]),
		ipxact.WireTypeDef(type_name="logic", view_refs=[ipxact.TextValue(value="hierarchical")]),
	]
	assert "  output logic [15:0] gpio_o" in _top_port_lines(linked)


def test_inout_top_port_stays_a_wire(linked):  # an inout must be a net
	port = _top_port(linked, "gpio_o")
	port.wire.direction = ipxact.Direction.INOUT
	_type_def(port, "logic")
	assert "  inout wire [15:0] gpio_o" in _top_port_lines(linked)


def test_top_port_not_in_the_view_is_refused(linked):  # IEEE 1685-2022 C.29
	_type_def(_top_port(linked, "gpio_o"), "logic", "sim")
	message = "for other views only, so it is not in view 'hierarchical'"
	with pytest.raises(ValueError, match=message):
		_top_port_lines(linked)


def test_views_giving_a_top_port_different_types_are_refused(linked):
	view, instantiation = _top_view(linked)
	instantiation.language = "systemverilog"
	model = linked.component.model
	model.component_instantiations.append(
		ipxact.ComponentInstantiation(name="verilog_rtl", module_name="soc_a", language="verilog")
	)
	model.views.append(
		ipxact.View(
			name="verilog",
			component_instantiation_ref="verilog_rtl",
			design_instantiation_ref=view.design_instantiation_ref,
		)
	)
	message = "different types: view 'hierarchical' gives 'logic', view 'verilog' gives 'wire'"
	with pytest.raises(ValueError, match=message):
		_top_port_lines(linked)
