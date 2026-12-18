"""D4 and D5: each instance is written with the module its component names. Each case changes
the linked example's CPU."""
import copy
import dataclasses
import re

import ipxact
import pytest
from conftest import EXPECTED_SOC_A

from rtlgen import RtlExporter, _instance_instantiation, _instance_lines
from rtlgen.helpers import LINE_LIMIT, _connection_line

# Instance name -> module name, in the example's design order.
EXAMPLE_MODULES = {
	"cpu": "cpu",
	"bus": "apb_interconnect",
	"uart": "uart",
	"gpio": "gpio",
	"debug": "debug",
}


def _cpu(linked):
	return linked.instances["cpu"]


def _model(linked):
	return _cpu(linked).component.model


def _add_view(linked, module_name):
	"""A second view of the CPU, through a component instantiation of its own."""
	model = _model(linked)
	view = copy.deepcopy(model.views[0])
	view.name = "second"
	view.component_instantiation_ref = "second_inst"
	instantiation = copy.deepcopy(model.component_instantiations[0])
	instantiation.name = "second_inst"
	instantiation.module_name = module_name
	model.views.append(view)
	model.component_instantiations.append(instantiation)


def test_the_example(linked):
	modules = {name: _instance_instantiation(i).module_name for name, i in linked.instances.items()}
	assert list(modules.items()) == list(EXAMPLE_MODULES.items())


def test_the_example_lines(linked):  # design order, 2-space indent, as in EXPECTED_SOC_A
	body = EXPECTED_SOC_A.split("  // Instances\n", 1)[1]
	assert _instance_lines(linked) == body[: -len("endmodule\n")]


def test_view_without_references_is_ignored(linked):  # D4
	_model(linked).views.append(ipxact.View(name="docs"))
	assert _instance_instantiation(_cpu(linked)).module_name == "cpu"


# Which views make a component hierarchical (test_hierarchy.py has the rest).

def _design_instantiation(name="sub", design="soc_a.design"):
	return ipxact.DesignInstantiation(
		name=name, design_ref=ipxact.VLNVRef("example.org", "design", design, "1.0")
	)


@pytest.mark.parametrize(
	"field, message",
	[
		("design_instantiation_ref", "refers to design instantiation 'sub', which the component"),
		("design_configuration_instantiation_ref", "only through a design configuration"),
	],
)
def test_hierarchical_view_rtlgen_cant_follow_is_refused(linked, field, message):
	setattr(_model(linked).views[0], field, "sub")
	with pytest.raises(ValueError, match=message):
		_instance_lines(linked)


def test_hierarchical_view_beside_an_rtl_view_is_refused(linked):  # needs a design configuration
	_model(linked).views.append(ipxact.View(name="hierarchical", design_instantiation_ref="sub"))
	_model(linked).design_instantiations.append(_design_instantiation())
	message = "has hierarchical view(s) 'hierarchical' and view(s) 'rtl_view' naming only an RTL"
	with pytest.raises(ValueError, match=re.escape(message)):
		_instance_lines(linked)


def test_hierarchical_views_referencing_different_designs_are_refused(linked):
	model = _model(linked)
	model.views[0].design_instantiation_ref = "sub"
	model.views.append(ipxact.View(name="other", design_instantiation_ref="other"))
	model.design_instantiations += [_design_instantiation(), _design_instantiation("other", "x")]
	with pytest.raises(ValueError, match="reference different designs: view 'rtl_view' gives"):
		_instance_lines(linked)


def test_view_referring_to_a_missing_instantiation_is_refused(linked):  # D4
	_model(linked).views[0].component_instantiation_ref = "nope"
	with pytest.raises(ValueError, match="'nope', which the component does not have"):
		_instance_instantiation(_cpu(linked)).module_name


@pytest.mark.parametrize("missing", [None, ""])
def test_instantiation_without_module_name_names_the_component(linked, missing):  # 6.15.3.2 f
	_model(linked).component_instantiations[0].module_name = missing
	component = _cpu(linked).component
	component.vlnv = dataclasses.replace(component.vlnv, name="cpu_core")
	assert "  cpu_core cpu (\n" in _instance_lines(linked)


def test_component_name_that_is_not_an_identifier_is_refused(linked):  # D5
	_model(linked).component_instantiations[0].module_name = None
	component = _cpu(linked).component
	component.vlnv = dataclasses.replace(component.vlnv, name="cpu.core")
	with pytest.raises(ValueError, match="module name 'cpu.core' of component"):
		_instance_lines(linked)


def test_no_view_with_component_instantiation_ref_is_refused(linked):  # D4
	_model(linked).views[0].component_instantiation_ref = None
	with pytest.raises(ValueError, match="no view of component .* has a componentInstantiationRef"):
		_instance_instantiation(_cpu(linked)).module_name


def test_no_model_is_refused(linked):  # D4
	_cpu(linked).component.model = None
	with pytest.raises(ValueError, match="has a componentInstantiationRef"):
		_instance_instantiation(_cpu(linked)).module_name


def test_two_views_with_the_same_name_are_accepted(linked):  # D4
	_add_view(linked, "cpu")
	assert _instance_instantiation(_cpu(linked)).module_name == "cpu"


def test_two_views_with_different_names_are_refused(linked):  # D4
	_add_view(linked, "cpu2")
	with pytest.raises(ValueError, match="view 'rtl_view' gives 'cpu', view 'second' gives 'cpu2'"):
		_instance_instantiation(_cpu(linked)).module_name


@pytest.mark.parametrize("language", ["systemverilog", "SystemVerilog", " systemverilog ", None, ""])
def test_systemverilog_or_no_language_is_accepted(linked, language):  # D4
	_model(linked).component_instantiations[0].language = language
	assert _instance_instantiation(_cpu(linked)).module_name == "cpu"


@pytest.mark.parametrize("language", ["verilog", "Verilog", "vhdl"])
def test_other_language_is_refused(linked, language):  # D4
	_model(linked).component_instantiations[0].language = language
	with pytest.raises(ValueError, match=f"is in language '{language}': only SystemVerilog"):
		_instance_instantiation(_cpu(linked)).module_name


def test_virtual_component_is_refused(linked):  # D4
	_model(linked).component_instantiations[0].is_virtual = True
	with pytest.raises(ValueError, match="is virtual .* virtual components are not supported yet"):
		_instance_instantiation(_cpu(linked)).module_name


@pytest.mark.parametrize("name", ["c.p.u", "2cpu", "cpu-0", "cpu 0"])
def test_module_name_of_bad_form_is_refused(linked, name):  # D5
	_model(linked).component_instantiations[0].module_name = name
	with pytest.raises(ValueError, match="module name .* is not a legal SystemVerilog identifier"):
		_instance_instantiation(_cpu(linked)).module_name


@pytest.mark.parametrize("name", ["cpu.0", "0cpu", "cpu 0"])
def test_instance_name_of_bad_form_is_refused(linked, name):  # D5
	_cpu(linked).instance_name = name
	with pytest.raises(ValueError, match="instance name .* is not a legal SystemVerilog identifier"):
		_instance_lines(linked)


@pytest.mark.parametrize("name", ["_cpu", "cpu$1", "Cpu_2"])
def test_instance_name_of_good_form_is_accepted(linked, name):  # D5
	_cpu(linked).instance_name = name
	assert f"  cpu {name} (" in _instance_lines(linked)


def test_refused_instance_writes_nothing(library, linked, tmp_path):
	linked.instances["uart"].component.model.component_instantiations[0].language = "vhdl"
	with pytest.raises(ValueError, match="language 'vhdl'"):
		RtlExporter().export(library, tmp_path)
	assert list(tmp_path.iterdir()) == []


# Long concatenations (D51).

LONG = [f"apb_rt_peripheral{n}_PSEL_A" for n in range(5)]  # 5 x 26 characters


def test_short_concatenation_stays_on_one_line():
	assert _connection_line("m_psel_o", "{a_PSEL, b_PSEL}") == "    .m_psel_o({a_PSEL, b_PSEL})"


def test_long_concatenation_is_one_part_per_line():
	line = _connection_line("m_psel_oA", "{" + ", ".join(LONG) + "}")
	assert line == "    .m_psel_oA({\n" + ",\n".join(f"      {net}" for net in LONG) + "\n    })"
	assert max(len(part) for part in line.split("\n")) <= LINE_LIMIT


def test_concatenation_is_wrapped_when_its_comma_would_pass_the_limit():
	expression = "{" + "a" * (LINE_LIMIT - 1 - len("    .p({, b})")) + ", b}"
	assert len(f"    .p({expression})") == LINE_LIMIT - 1
	assert "\n" not in _connection_line("p", expression)
	assert "\n" in _connection_line("p", expression.replace("{a", "{aa"))


@pytest.mark.parametrize(
	"expression",
	[
		"390'h" + "f" * 100,  # one literal: nothing to wrap
		"{" + ", ".join(LONG[:2]) + ", {" + ", ".join(LONG[2:]) + "}}",  # nested: left as it is
	],
)
def test_what_cannot_be_split_stays_on_one_line(expression):
	assert _connection_line("MEM_MAP", expression) == f"    .MEM_MAP({expression})"
