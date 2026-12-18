import copy

import ipxact
import pytest
import xactflow


from rtlgen import _instance_lines


def _expression(value):
	return ipxact.Expression(value=value)


def _baudrate(linked):
	return linked.instances["uart"].component.model.component_instantiations[0].module_parameters[0]


@pytest.mark.parametrize("usage_type", ["typed", None])
def test_typed_baudrate(linked, usage_type):
	_baudrate(linked).usage_type = usage_type
	assert "    .BAUDRATE(9600)\n" in _instance_lines(linked)


@pytest.mark.parametrize("usage_type", ["nontyped", "runtime"])
def test_nontyped_baudrate(linked, usage_type):
	_baudrate(linked).usage_type = usage_type
	with pytest.raises(ValueError, match=f"usageType '{usage_type}'"):
		_instance_lines(linked)


def test_illegal_module_parameter_name(linked):
	_baudrate(linked).name = "2BAUD"
	with pytest.raises(ValueError, match="'2BAUD'"):
		_instance_lines(linked)


def test_duplicate_module_parameter(linked):
	parameters = linked.instances["uart"].component.model.component_instantiations[0].module_parameters
	parameters.append(copy.copy(_baudrate(linked)))
	with pytest.raises(ValueError, match="'BAUDRATE' twice"):
		_instance_lines(linked)


def _add_uart_view(linked, baudrate):
	"""A second view of the UART, through an instantiation of its own giving BAUDRATE."""
	model = linked.instances["uart"].component.model
	view = copy.deepcopy(model.views[0])
	view.name = "sim_view"
	view.component_instantiation_ref = "uart_sim"
	instantiation = copy.deepcopy(model.component_instantiations[0])
	instantiation.name = "uart_sim"
	instantiation.module_parameters[0].value.value = baudrate
	model.views.append(view)
	model.component_instantiations.append(instantiation)


def test_views_with_different_module_parameters_are_refused(linked):
	_add_uart_view(linked, "19200")
	with pytest.raises(ValueError, match="give different module parameters"):
		_instance_lines(linked)


def test_views_with_the_same_module_parameters_are_accepted(linked):
	_add_uart_view(linked, "BAUDRATE")
	assert "    .BAUDRATE(9600)\n" in _instance_lines(linked)


@pytest.mark.parametrize("text", ["NOPE", '"fast"'])
def test_value_that_cannot_be_worked_out_is_refused(linked, text):
	overrides = linked.instances["uart"].source.component_ref.config_element_values
	overrides["BAUDRATE"].value = text
	with pytest.raises(ValueError, match="instance 'uart': module parameter 'BAUDRATE'") as caught:
		_instance_lines(linked)
	assert isinstance(caught.value.__cause__, xactflow.ExpressionError)


# A worked-out value of 2**31 or more is sized hex at its own length, as a plain decimal is a
# signed 32-bit number in SystemVerilog (IEEE 1800-2017 5.7.1): from 2**31 it turns negative (D37,
# D47).

@pytest.mark.parametrize(
	"value, written",
	[
		("BAUDRATE * 223696", "2147481600"),  # 31 bits: plain decimal
		("BAUDRATE * 223697", "32'h80001d80"),  # 32 bits: a decimal would be negative (D47)
		("BAUDRATE * 447392", "32'hfffff000"),
		("BAUDRATE * 447393", "33'h100001580"),  # 33 bits
		("{2{BAUDRATE}}", "46'h258000002580"),  # a replication is no list of parts (D52)
	],
)
def test_wide_value_is_sized_hex(linked, value, written):
	overrides = linked.instances["uart"].source.component_ref.config_element_values
	overrides["BAUDRATE"].value = "32'd9600"  # sized, as a concatenation needs
	_baudrate(linked).value = _expression(value)
	assert f"    .BAUDRATE({written})\n" in _instance_lines(linked)


# A wide concatenation, such as a decoder's table, is written part by part (D52).

def _table(linked, value, type=None):
	"""The UART's module parameter set to a component parameter TABLE of value, as Triglav's
	interconnects give their tables; BAUDRATE is 32'd9600, sized, as a concatenation needs."""
	instance = linked.instances["uart"]
	instance.source.component_ref.config_element_values["BAUDRATE"].value = "32'd9600"
	instance.component.parameters.append(
		ipxact.Parameter(name="TABLE", parameter_id="TABLE", value=_expression(value), type=type)
	)
	_baudrate(linked).value = _expression("TABLE")


@pytest.mark.parametrize(
	"value, written",
	[
		("{BAUDRATE, 32'd0}", "{32'h00002580, 32'h00000000}"),
		("{8'd1, BAUDRATE}", "{8'h01, 32'h00002580}"),  # each part at its own width
		("{BAUDRATE, BAUDRATE + 32'd1, 32'd0}", "{32'h00002580, 32'h00002581, 32'h00000000}"),
		("{ {BAUDRATE, 8'd1}, 32'd2 }", "{40'h0000258001, 32'h00000002}"),  # top-level parts only
	],
)
def test_wide_concatenation_is_written_part_by_part(linked, value, written):
	_table(linked, value)
	assert f"    .BAUDRATE({written})" in _instance_lines(linked)


def test_concatenation_in_the_module_parameter_itself_is_split(linked):
	_table(linked, "32'd0")
	_baudrate(linked).value = _expression("{BAUDRATE, 32'd0}")
	assert "    .BAUDRATE({32'h00002580, 32'h00000000})" in _instance_lines(linked)


def test_long_table_is_one_part_per_line(linked):  # D51
	_table(linked, "{" + ", ".join(["BAUDRATE"] * 8) + "}")
	parts = ",\n".join(["      32'h00002580"] * 8)
	assert f"    .BAUDRATE({{\n{parts}\n    }})" in _instance_lines(linked)


def test_narrow_concatenation_stays_plain_decimal(linked):  # D7: under 2**31
	_table(linked, "{8'd0, BAUDRATE}")
	assert "    .BAUDRATE(9600)" in _instance_lines(linked)


def test_parts_that_do_not_give_back_the_value_are_one_literal(linked):
	# longint cuts the 96-bit concatenation to its low 64 bits, which the parts would not show.
	_table(linked, "{32'hff000001, 32'd2, 32'd3}", type="longint")
	assert "    .BAUDRATE(34'h200000003)" in _instance_lines(linked)


@pytest.mark.parametrize(
	"value, written",
	[("-BAUDRATE * 223696", "-2147481600"), ("BAUDRATE - 9600 - 2147483647", "-2147483647")],
)
def test_negative_value_is_plain_decimal(linked, value, written):
	_baudrate(linked).value = _expression(value)
	assert f"    .BAUDRATE({written})\n" in _instance_lines(linked)


@pytest.mark.parametrize(
	"value, number",
	[
		("BAUDRATE - 9600 - 2147483648", "-2147483648"),
		("-BAUDRATE * 223697", "-2147491200"),
		("-BAUDRATE * 447393", "-4294972800"),
	],
)
def test_negative_wide_value_is_refused(linked, value, number):
	_baudrate(linked).value = _expression(value)
	message = f"module parameter 'BAUDRATE' works out to {number}: a negative value below -2147483647"
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)
