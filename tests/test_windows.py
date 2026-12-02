"""Step 10b: the address windows of decoders, read from transparent bridges (IEEE 1685-2022
6.7.6.2, 6.7.5.2, 13.5). Each case turns the example's bus, an APB interconnect with targets s0
and s1 and initiators m0 to m2, into a transparent bridge: both targets bridge to the three
initiators, and each initiator has an address space and a base address."""
import re

import ipxact
import pytest

from rtlgen import _windows

SPACES = {"m0": ("32'h0", "32'h1000"), "m1": ("32'h1000", "32'h1000"), "m2": ("32'h2000", "'h100")}


def _expression(value):
	return ipxact.Expression(value=value)


def _bus(linked):
	return linked.instances["bus"].component


def _interface(linked, name):
	return next(b for b in _bus(linked).bus_interfaces if b.name == name)


def _bridge(linked, spaces=SPACES, bridged=("m0", "m1", "m2")):
	"""Make bus a transparent bridge from s0 and s1 to the initiators bridged, each initiator in
	spaces with an address space of its own: name -> (baseAddress, range)."""
	for target in ("s0", "s1"):
		_interface(linked, target).target = ipxact.TargetInterface(
			transparent_bridges=[ipxact.TransparentBridge(initiator_ref=name) for name in bridged]
		)
	for name, (base, size) in spaces.items():
		_interface(linked, name).initiator = ipxact.InitiatorInterface(
			address_space_ref=f"{name}_space", base_address=_expression(base)
		)
		_bus(linked).address_spaces.append(ipxact.AddressSpace(
			name=f"{name}_space", range=_expression(size), width=_expression("32")
		))
	return linked


def _refused(linked, message):
	with pytest.raises(ValueError, match=re.escape(message)):
		_windows(linked)


def test_instances_with_no_bridge_have_no_windows(linked):
	assert _windows(linked) == {}


def test_windows_are_the_bridged_initiators(linked):
	expected = [("m0", 0x0, 0x1000), ("m1", 0x1000, 0x1000), ("m2", 0x2000, 0x100)]
	assert _windows(_bridge(linked)) == {"bus": expected}


def test_windows_follow_the_components_interface_order(linked):
	_bridge(linked, bridged=("m2", "m0", "m1"))
	assert [name for name, base, size in _windows(linked)["bus"]] == ["m0", "m1", "m2"]


def test_an_initiator_no_bridge_references_has_no_window(linked):
	_bridge(linked, bridged=("m0", "m2"))
	assert [name for name, base, size in _windows(linked)["bus"]] == ["m0", "m2"]


def test_windows_take_the_instances_parameter_values(linked):
	_bus(linked).parameters.append(ipxact.Parameter(
		name="BASE", value=_expression("32'h0"), parameter_id="BASE", resolve="user"
	))
	linked.instances["bus"].source.component_ref.config_element_values["BASE"] = (
		_expression("32'h40000000")
	)
	_bridge(linked, {"m0": ("BASE + 32'h10", "32'h8")}, bridged=("m0",))
	assert _windows(linked) == {"bus": [("m0", 0x40000010, 0x8)]}


def test_address_unit_bits_of_8_are_accepted(linked):
	_bridge(linked)
	_bus(linked).address_spaces[0].address_unit_bits = _expression("8")
	assert _windows(linked)["bus"][0] == ("m0", 0x0, 0x1000)


# Decision 8: what rtlgen can't read is refused, naming the instance and the interface.

WHERE = "instance 'bus' (component example.org:ip:apb_interconnect:1.0)"


def test_opaque_bridge_is_refused(linked):
	_bridge(linked)
	_bus(linked).memory_maps.append(ipxact.MemoryMap(
		name="map", items=[ipxact.SubspaceMap(name="sub", initiator_ref="m0")]
	))
	_refused(linked, f"{WHERE}: memory map 'map' maps initiator interface 'm0' in a subspaceMap")


@pytest.mark.parametrize("reference", ["m9", "s1"])
def test_bridge_to_no_initiator_is_refused(linked, reference):  # SCR 3.6
	_bridge(linked, bridged=("m0", reference))
	message = f"a transparentBridge references '{reference}', which is not an initiator interface"
	_refused(linked, f"{WHERE}: {message} of the component (SCR 3.6)")


@pytest.mark.parametrize(
	"change, message",
	[
		(
			lambda initiator: setattr(initiator, "address_space_ref", None),
			"initiator interface 'm1' is bridged to but has no addressSpaceRef",
		),
		(
			lambda initiator: setattr(initiator, "base_address", None),
			"initiator interface 'm1' has no baseAddress",
		),
		(
			lambda initiator: setattr(initiator, "address_space_ref", "nowhere"),
			"initiator interface 'm1' names address space 'nowhere', which the component",
		),
	],
)
def test_initiator_rtlgen_cant_read_is_refused(linked, change, message):
	_bridge(linked)
	change(_interface(linked, "m1").initiator)
	_refused(linked, f"{WHERE}: {message}")


@pytest.mark.parametrize(
	"spaces, message",
	[
		({"m0": ("NOPE", "32'h10")}, "its baseAddress NOPE, which cannot be worked out"),
		({"m0": ("-1", "32'h10")}, "which works out to -1: an address can't be negative"),
		({"m0": ("32'h0", "1.5")}, "which works out to 1.5: a range is a whole number"),
		({"m0": ("32'h0", "0")}, "address space 'm0_space' has a range of 0"),
	],
)
def test_value_rtlgen_cant_use_is_refused(linked, spaces, message):
	_bridge(linked, spaces, bridged=("m0",))
	_refused(linked, f"{WHERE}: initiator interface 'm0'")
	_refused(linked, message)


@pytest.mark.parametrize(
	"bits, message",
	[("16", "addressUnitBits 16: only 8"), ("4", "addressUnitBits 4: only 8"), ("8.5", "8.5")],
)
def test_address_unit_bits_other_than_8_are_refused(linked, bits, message):
	_bridge(linked)
	_bus(linked).address_spaces[1].address_unit_bits = _expression(bits)
	_refused(linked, f"{WHERE}: initiator interface 'm1'")
	_refused(linked, message)
