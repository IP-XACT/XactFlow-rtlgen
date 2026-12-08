# Checks that belong to XactFlow

rtlgen does not repeat checks that XactFlow makes (D35). A check whose condition an IEEE
1685-2022 Annex B semantic consistency rule (SCR) forbids belongs to XactFlow. Until XactFlow
implements that SCR, rtlgen keeps its own check, and the message names the SCR. This file lists
those checks, so that each can be removed when its SCR lands.

The list holds only the checks that an SCR covers fully, where valid input never reaches the
refusal. About 30 other refusals overlap an SCR in part: they also refuse valid input that rtlgen
cannot write yet, so they stay whatever XactFlow checks.

Checked against XactFlow 0.5.1 (2026-12-02), which implements 32 of the 281 SCRs: 1.2, 1.5, 1.9, 2.1
to 2.10, 2.17, 6.1 to 6.9, 6.12, 6.19, 6.22, 6.24, 6.50, 6.57 to 6.59 and 13.5. The checks it took
over from 0.5.0's list (6.24, 6.1 and 6.9) are gone from rtlgen (D42).

## At each XactFlow release

1. List the SCRs the release implements that it did not before.
2. For each one in the table below, check two things in XactFlow's code before removing
   rtlgen's check:
   - **Same documents.** XactFlow's check must reach every document rtlgen relies on: the
     component that holds the design, every instance's component, and each sub-design (rtlgen
     links each sub-design with `xactflow.link()`, so post-configuration checks run there too).
     XactFlow 0.5.0's SCR 1.2, for example, checks the instances' components only.
   - **Same values.** rtlgen works out widths and ranges with the design's parameter values. A
     single-document check sees only the parameters' defaults, so a check that depends on
     values is covered only when XactFlow also runs it after configuration.
3. Remove rtlgen's check and its tests, and update this file.

## The checks

| rtlgen                       | Refuses                                                                          | SCR        | In XactFlow 0.5.0                 | Remove when XactFlow                                                |
|------------------------------|----------------------------------------------------------------------------------|------------|-----------------------------------|---------------------------------------------------------------------|
| `_modules`                   | a design hierarchy that loops back to a component above                          | 1.42       | no                                | checks 1.42 over the whole hierarchy, sub-designs included          |
| `_check_required_interfaces` | an instance bus interface with `connectionRequired` that no interconnection uses | 2.15       | no                                | checks 2.15                                                         |
| `_default_value`             | `tiedValue="default"` on an output                                               | 6.25, 6.23 | no                                | checks 6.25                                                         |
| `_default_value`             | `tiedValue="default"` on a port with no driver                                   | 6.25       | no                                | checks 6.25                                                         |
| `_default_value`             | `tiedValue="default"` on a port whose driver is a clock or single-shot driver    | 6.25       | no                                | checks 6.25, reading such a driver as no default value              |
| `_port_map_pieces`           | a logical bit mapped twice in one bus interface                                  | 6.20       | no                                | checks 6.20 after configuration                                     |
| `_logical_bits`              | a logical range and a physical side of different sizes                           | 6.18       | no                                | checks 6.18 after configuration                                     |
| `_abstraction_port`          | an abstraction definition that is not in the library                             | 1.2        | yes, for instance components only | checks 1.2 for the containing component's bus interfaces too        |
| `_abstraction_port`          | a logical port that the abstraction definition defines as transactional          | 6.13       | no                                | checks 6.13                                                         |
| `_abstraction_port`          | a logical port with `match` that only one side of a connection maps              | 6.33       | no                                | checks 6.33, hierarchical connections included                      |
| `_check_port_maps`           | a port map to a physical port that the component does not have                   | 2.19       | no                                | checks 2.19                                                         |
| `_sub_design`                | a hierarchical instance's design that is not in the library                      | 1.2, 1.5   | yes, for the top's component only | checks 1.2 and 1.5 for the components of hierarchical instances too |
| `_windows`                   | a `transparentBridge` to an interface that is not an initiator                   | 3.6        | no                                | checks 3.6                                                          |

## Not on the list

- Refusals that also refuse valid input, such as an interconnection's modes (SCR 2.4 to 2.10
  forbid some pairs, and rtlgen cannot write the rest yet), broadcast (SCR 2.17), directions on a
  bus net (SCR 6.5 to 6.7, 6.9), or a value that cannot be worked out (SCR 5.17 to 5.19).
- The value rules for ties and defaults (D22): IEEE 1685-2022 C.7.10.2 says a tool
  "should attempt to cast" a value, so refusing a negative, real or too-big value is rtlgen's own
  choice, not an SCR's.
- Input that rtlgen accepts against an SCR: a module parameter value `pkg::NAME` breaks SCR 5.1
  (D31). Once XactFlow implements SCR 5.1 or 5.18, it reports such a design as an error and
  refuses it before rtlgen runs.
