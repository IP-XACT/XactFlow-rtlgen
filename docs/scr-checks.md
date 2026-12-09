# Checks that belong to XactFlow

rtlgen does not repeat checks that XactFlow makes (D35). A check whose condition an IEEE
1685-2022 Annex B semantic consistency rule (SCR) forbids belongs to XactFlow. Until XactFlow
implements that SCR, rtlgen keeps its own check, and the message names the SCR. This file lists
those checks, so that each can be removed when its SCR lands.

The list holds only the checks that an SCR covers fully, where valid input never reaches the
refusal. About 30 other refusals overlap an SCR in part: they also refuse valid input that rtlgen
cannot write yet, so they stay whatever XactFlow checks.

Checked against XactFlow 0.5.2 (2026-12-09), which implements 42 of the 281 SCRs: 1.2, 1.5, 1.9,
1.42, 2.1 to 2.10, 2.15, 2.17, 2.19, 3.6, 6.1 to 6.9, 6.12, 6.13, 6.18 to 6.20, 6.22 to 6.25, 6.33,
6.50, 6.57 to 6.59 and 13.5. The checks 0.5.1 took over from 0.5.0's list (6.24, 6.1 and 6.9) are
gone from rtlgen (D42), and so is the rest of the list, which 0.5.2 took over (D45).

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

None at the moment. A new check that an SCR covers fully goes here, in a table with the columns
rtlgen (the function), Refuses, SCR, In XactFlow (whether the latest release checks it) and
Remove when XactFlow.

## Not on the list

- Refusals that also refuse valid input, such as an interconnection's modes (SCR 2.4 to 2.10
  forbid some pairs, and rtlgen cannot write the rest yet), broadcast (SCR 2.17), directions on a
  bus net (SCR 6.5 to 6.7, 6.9), or a value that cannot be worked out (SCR 5.17 to 5.19).
- The size check of a logical range (`_logical_bits`, SCR 6.18). XactFlow registers 6.18 as a
  single-document check, not a post-configuration one, so it checks each component with its
  parameters' default values. rtlgen works the sizes out with each instance's values, where
  they can differ, so it keeps its check.
- The value rules for ties and defaults (D22): IEEE 1685-2022 C.7.10.2 says a tool
  "should attempt to cast" a value, so refusing a negative, real or too-big value is rtlgen's own
  choice, not an SCR's.
- Input that rtlgen accepts against an SCR: a module parameter value `pkg::NAME` breaks SCR 5.1
  (D31). Once XactFlow implements SCR 5.1 or 5.18, it reports such a design as an error and
  refuses it before rtlgen runs.
