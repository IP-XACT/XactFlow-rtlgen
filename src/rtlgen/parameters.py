"""An instance's module parameters and how their values are written (D6, D7, D37, D47, D48, D52)."""

import xactflow

from .helpers import (
	_IDENTIFIER,
	_NOT_A_PARAMETER,
	_check_name,
	_concatenation_parts,
	_connection_line,
	_package_note,
	_resolver,
)


def _module_parameter_lines(instance, instantiation):
	"""'    .<name>(<value>)' for every module parameter of the instantiation, in its order, with
	its value in this design (D6, D7)."""
	names = set()
	resolve = _resolver(instance)
	for parameter in instantiation.module_parameters:
		_check_name(
			parameter.name,
			f"module parameter name '{parameter.name}' of instance '{instance.instance_name}'"
		)
		if parameter.name in names:
			raise ValueError(
				f"instance '{instance.instance_name}' gives module parameter '{parameter.name}' twice"
			)
		names.add(parameter.name)
	return [
		_connection_line(parameter.name, _module_parameter_value(parameter, resolve, instance))
		for parameter in instantiation.module_parameters
	]


def _module_parameter_value(parameter, resolve, instance):
	"""A module parameter's value as written: as it stands when it refers to no parameter, else
	worked out by XactFlow's evaluator and written as _evaluated_text writes it (D7). A name from a
	SystemVerilog package can't be worked out, so it is refused like any such value (D48)."""
	if parameter.usage_type not in ("typed", None):
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' has "
			f"usageType '{parameter.usage_type}': only typed module parameters are supported"
		)
	text = parameter.value.value.strip()
	if not _IDENTIFIER.search(_NOT_A_PARAMETER.sub(" ", text)):
		return text
	try:
		value = xactflow.evaluate(parameter, resolve)
	except xactflow.ExpressionError as error:
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' "
			f"('{text}') cannot be worked out: {error}{_package_note(text, resolve)}"
		) from error
	if isinstance(value, int) and value >= 1 << 31:
		parts = _parts_text(parameter, value, resolve)
		if parts is not None:
			return parts
	return _evaluated_text(value, parameter, instance)


def _parts_text(parameter, value, resolve):
	"""A wide value written part by part (D52), when the module parameter's value is, or names
	through parameter values, a concatenation '{a, b, ...}': each part worked out on its own, at
	its own width, in hex with every digit, '{32'h00000000, 32'h0000002c, ...}'. A part's width is
	what XactFlow gives '{1'b1, <part>}' less the marker bit, as evaluate() gives no width. None,
	for one literal (D37), when the value is no concatenation, a part cannot be worked out this
	way, or the parts do not give back value, as when a parameter's type cuts it."""
	text = parameter.value.value.strip()
	followed = set()
	while _IDENTIFIER.fullmatch(text) and text not in followed:
		followed.add(text)
		try:
			text = resolve(text).value.value.strip()
		except (xactflow.ExpressionError, AttributeError):
			return None
	parts = _concatenation_parts(text)
	if parts is None or len(parts) < 2:
		return None
	written = []
	rebuilt = 0
	for part in parts:
		try:
			marked = xactflow.evaluate(f"{{1'b1, {part}}}", resolve)
		except xactflow.ExpressionError:
			return None
		if not isinstance(marked, int) or marked < 2:
			return None
		width = marked.bit_length() - 1
		bits = marked - (1 << width)
		written.append(f"{width}'h{bits:0{(width + 3) // 4}x}")
		rebuilt = rebuilt << width | bits
	if rebuilt != value:
		return None
	return "{" + ", ".join(written) + "}"


def _evaluated_text(value, parameter, instance):
	"""A module parameter's worked-out value as written: plain decimal (D7), or, for a whole number
	of 2**31 or more, sized hex at its own bit length (D37, D47). A plain decimal is a signed 32-bit
	number in SystemVerilog (IEEE 1800-2017 5.7.1): from 2**31 it would turn negative and
	sign-extend into a wider parameter. A negative number below -(2**31 - 1) is refused."""
	if not isinstance(value, int) or value.bit_length() <= 31:
		return str(value)
	if value < 0:
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' works out "
			f"to {value}: a negative value below -2147483647 is not supported yet"
		)
	return f"{value.bit_length()}'h{value:x}"
