"""An instance's module parameters and how their values are written (D6, D7, D31, D37, D47)."""

import xactflow

from .helpers import (
	_IDENTIFIER,
	_NOT_A_PARAMETER,
	_PACKAGE_NAME,
	_check_name,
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
		f"    .{parameter.name}({_module_parameter_value(parameter, resolve, instance)})"
		for parameter in instantiation.module_parameters
	]


def _module_parameter_value(parameter, resolve, instance):
	"""A module parameter's value as written: as it stands when it refers to no parameter, the
	package name it comes to (_package_value), else worked out by XactFlow's evaluator and
	written as _evaluated_text writes it (D7)."""
	if parameter.usage_type not in ("typed", None):
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' has "
			f"usageType '{parameter.usage_type}': only typed module parameters are supported"
		)
	text = parameter.value.value.strip()
	if not _IDENTIFIER.search(_NOT_A_PARAMETER.sub(" ", text)):
		return text
	package_value = _package_value(parameter, resolve, instance)
	if package_value is not None:
		return package_value
	try:
		value = xactflow.evaluate(parameter, resolve)
	except xactflow.ExpressionError as error:
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' "
			f"('{text}') cannot be worked out: {error}{_package_note(text, resolve)}"
		) from error
	return _evaluated_text(value, parameter, instance)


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


def _package_value(parameter, resolve, instance):
	"""A module parameter's value when it comes to a name from a SystemVerilog package,
	'pkg::NAME', written as it stands: its own value, or, while the value is exactly one
	parameter's name, that parameter's value in this design. None when it comes to anything else.
	Refused when the module parameter or a parameter on the way has a minimum or maximum, which
	can't be checked against a package name."""
	limited = []
	current, names = parameter, []
	while True:
		if any(
			limit is not None
			for limit in (
				current.minimum, current.maximum, current.value.minimum, current.value.maximum
			)
		):
			limited.append(current)
		text = current.value.value.strip()
		if _PACKAGE_NAME.fullmatch(text):
			break
		if not _IDENTIFIER.fullmatch(text) or text in names:
			return None
		names.append(text)
		try:
			current = resolve(text)
		except xactflow.ExpressionError:
			return None
	if limited:
		what = (
			f"module parameter '{parameter.name}'" if limited[0] is parameter
			else f"parameter '{limited[0].parameter_id}'"
		)
		raise ValueError(
			f"instance '{instance.instance_name}': module parameter '{parameter.name}' comes to "
			f"'{text}', a name from a SystemVerilog package, but {what} has a minimum or "
			"maximum, which can't be checked against it"
		)
	return text
