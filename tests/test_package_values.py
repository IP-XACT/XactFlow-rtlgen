"""Step 9a: a module parameter whose value comes to a name from a SystemVerilog package,
'pkg::NAME', is written as it stands. Each case changes the UART's BAUDRATE: its module
parameter's value is 'BAUDRATE', the component parameter it names, which the design overrides
to 9600."""
import copy
import re

import ipxact
import pytest

from rtlgen import _ad_hoc_nets, _instance_lines

IRQ = "uart_irq_o_to_cpu_irq_i"
RX = "uart_rx_i_to_uart_rx_i"
NOTE = "is a name from a SystemVerilog package: rtlgen writes one only as the whole value of a "


def _module_parameter(linked):
	"""The UART's module parameter BAUDRATE."""
	return linked.instances["uart"].component.model.component_instantiations[0].module_parameters[0]


def _parameter(linked, parameter_id="BAUDRATE"):
	"""A parameter of the UART's component."""
	return next(
		p for p in linked.instances["uart"].component.parameters if p.parameter_id == parameter_id
	)


def _override(linked, value):
	"""Override the UART's BAUDRATE in the design to value."""
	linked.instances["uart"].source.component_ref.config_element_values["BAUDRATE"].value = value


def _add_parameter(linked, parameter_id, value):
	"""Add a parameter to the UART's component."""
	parameter = copy.deepcopy(_parameter(linked))
	parameter.parameter_id = parameter.name = parameter_id
	parameter.value.value = value
	linked.instances["uart"].component.parameters.append(parameter)
	return parameter


def _port(linked, instance, port_name):
	"""A port of an instance's component."""
	return next(p for p in linked.instances[instance].component.model.ports if p.name == port_name)


def _set_range(linked, instance, port_name, left, right):
	"""Give a port of an instance's component the range [left:right]."""
	_port(linked, instance, port_name).wire.vectors = [
		ipxact.Vector(left=ipxact.Expression(value=left), right=ipxact.Expression(value=right))
	]


# Decisions 1 and 2: a bare 'pkg::NAME', reached through plain references, is written as it
# stands.

@pytest.mark.parametrize(
	"value, written",
	[
		("uart_pkg::BAUD", "uart_pkg::BAUD"),
		("  uart_pkg::BAUD  ", "uart_pkg::BAUD"),
		("_pkg$1::BAUD_$2", "_pkg$1::BAUD_$2"),
	],
)
def test_package_name_in_the_override_is_written(linked, value, written):
	_override(linked, value)
	assert f"    .BAUDRATE({written})\n" in _instance_lines(linked)


def test_package_name_as_the_module_parameters_own_value_is_written(linked):
	_module_parameter(linked).value.value = "uart_pkg::BAUD"
	assert "    .BAUDRATE(uart_pkg::BAUD)\n" in _instance_lines(linked)


def test_package_name_as_the_parameters_default_is_written(linked):
	del linked.instances["uart"].source.component_ref.config_element_values["BAUDRATE"]
	_parameter(linked).value.value = "uart_pkg::BAUD"
	assert "    .BAUDRATE(uart_pkg::BAUD)\n" in _instance_lines(linked)


def test_package_name_through_two_references_is_written(linked):
	_add_parameter(linked, "BAUD_SRC", "uart_pkg::BAUD")
	_override(linked, "BAUD_SRC")
	assert "    .BAUDRATE(uart_pkg::BAUD)\n" in _instance_lines(linked)


def test_value_that_comes_to_a_number_is_still_worked_out(linked):  # D7
	_add_parameter(linked, "BAUD_SRC", "4800*2")
	_override(linked, "BAUD_SRC")
	assert "    .BAUDRATE(9600)\n" in _instance_lines(linked)


@pytest.mark.parametrize(
	"value, name",
	[
		("uart_pkg::BAUD + 1", "uart_pkg::BAUD"),
		("uart_pkg::BAUD[3]", "uart_pkg::BAUD"),
		("{uart_pkg::LOW, uart_pkg::HIGH}", "uart_pkg::LOW"),
		("uart_pkg::f(1)", "uart_pkg::f"),
		("a::b::c", "a::b"),
		("BAUD_SRC * 2", "uart_pkg::BAUD"),
	],
)
def test_package_name_inside_an_expression_is_refused(linked, value, name):
	_add_parameter(linked, "BAUD_SRC", "uart_pkg::BAUD")
	_override(linked, value)
	message = (
		re.escape("instance 'uart': module parameter 'BAUDRATE' ('BAUDRATE') cannot be worked out: ")
		+ f".* \\('{re.escape(name)}' {NOTE}"
	)
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


@pytest.mark.parametrize("value", ["uart_pkg :: BAUD", "$unit::BAUD", "uart_pkg::", "::BAUD"])
def test_other_scoped_forms_are_refused_without_the_note(linked, value):
	_override(linked, value)
	with pytest.raises(ValueError, match="module parameter 'BAUDRATE'") as caught:
		_instance_lines(linked)
	assert "SystemVerilog package" not in str(caught.value)


@pytest.mark.parametrize("loop", [["BAUDRATE"], ["BAUD_SRC", "BAUDRATE"]])
def test_references_that_loop_are_refused(linked, loop):
	if len(loop) == 2:
		_add_parameter(linked, "BAUD_SRC", "BAUDRATE")
	_override(linked, loop[0])
	with pytest.raises(ValueError, match="module parameter 'BAUDRATE' .*circular"):
		_instance_lines(linked)


# Decision 3: a limit can't be checked against a package name, and other places stay refused.

@pytest.mark.parametrize("limit", ["minimum", "maximum", "value.minimum", "value.maximum"])
@pytest.mark.parametrize(
	"owner, what",
	[
		("module", "module parameter 'BAUDRATE'"),
		("BAUDRATE", "parameter 'BAUDRATE'"),
		("BAUD_SRC", "parameter 'BAUD_SRC'"),
	],
)
def test_limit_on_the_way_to_a_package_name_is_refused(linked, owner, what, limit):
	source = _add_parameter(linked, "BAUD_SRC", "uart_pkg::BAUD")
	_override(linked, "BAUD_SRC")
	limited = {
		"module": _module_parameter(linked), "BAUDRATE": _parameter(linked), "BAUD_SRC": source
	}[owner]
	if limit.startswith("value."):
		limited = limited.value
	setattr(limited, limit.removeprefix("value."), "1")
	message = (
		"instance 'uart': module parameter 'BAUDRATE' comes to 'uart_pkg::BAUD', a name from a "
		f"SystemVerilog package, but {what} has a minimum or maximum, which can't be checked"
	)
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


def test_first_limit_on_the_way_is_named(linked):
	_add_parameter(linked, "BAUD_SRC", "uart_pkg::BAUD").maximum = "1"
	_module_parameter(linked).minimum = "1"
	_override(linked, "BAUD_SRC")
	with pytest.raises(ValueError, match="but module parameter 'BAUDRATE' has a minimum"):
		_instance_lines(linked)


def test_limit_off_the_way_is_no_matter(linked):
	_add_parameter(linked, "BAUD_SRC", "uart_pkg::BAUD")
	_add_parameter(linked, "OTHER", "uart_pkg::OTHER").minimum = "1"
	_override(linked, "BAUD_SRC")
	assert "    .BAUDRATE(uart_pkg::BAUD)\n" in _instance_lines(linked)


def test_package_name_in_a_port_range_is_refused(linked):
	_override(linked, "uart_pkg::BAUD")
	_set_range(linked, "uart", "rx_i", "BAUDRATE/1200-1", "0")
	message = (
		f"instance 'uart': the range of port 'rx_i' cannot be worked out: .* "
		f"\\('uart_pkg::BAUD' {NOTE}"
	)
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


def test_package_name_in_a_tie_is_refused(linked):
	connection = next(a for a in linked.design.ad_hoc_connections if a.name == IRQ)
	connection.tied_value = ipxact.Expression(value="soc_pkg::IRQ_OFF")
	linked.ad_hoc_connections[IRQ][:] = [
		r for r in linked.ad_hoc_connections[IRQ] if r.port.name == "irq_i"
	]
	linked.ad_hoc_external_ports[IRQ] = []
	message = f"to soc_pkg::IRQ_OFF, which cannot be worked out: .* \\('soc_pkg::IRQ_OFF' {NOTE}"
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


def test_package_name_in_a_part_select_is_refused(linked):
	_set_range(linked, "uart", "irq_o", "7", "0")
	_set_range(linked, "cpu", "irq_i", "3", "0")
	reference = next(r for r in linked.ad_hoc_connections[IRQ] if r.port.name == "irq_o")
	reference.source.part_select = ipxact.PartSelect(
		range=ipxact.Range(
			left=ipxact.Expression(value="soc_pkg::HIGH"), right=ipxact.Expression(value="0")
		)
	)
	message = (
		"the left bound of its range, soc_pkg::HIGH, cannot be worked out: .* "
		f"\\('soc_pkg::HIGH' {NOTE}"
	)
	with pytest.raises(ValueError, match=message):
		_ad_hoc_nets(linked)
