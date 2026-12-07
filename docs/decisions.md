# Decision log

What was decided, why, and what would reopen it. Newest last. A changed decision gets a new
entry, and the old one is marked superseded rather than edited.

---

## D1. Where the module name comes from
*2026-11-18 · active · item 5 superseded by D5 (2026-11-19); item 3's refusal of a missing
`moduleName` superseded by D28 (2026-11-30)*

- **Decision:** the module name is the `moduleName` that the containing component gives through
  the view instantiating the exported design. Every case where that is missing or unclear is
  refused.
  1. Which view gives the module name: the view whose `designInstantiationRef` names a design
     instantiation whose `designRef` is the exported design, the same rule `link()` uses to find
     the containing component. Its `componentInstantiationRef` gives the `moduleName`.
  2. No containing component (`linked.component` is `None`): refused, with a message to add the
     component that holds the design to the library (with archidesc, the `--then component`
     output).
  3. The view has no `componentInstantiationRef`, the reference names no component
     instantiation, or the component instantiation has no `moduleName`: refused, with a message
     naming the component, the view and what is missing.
  4. Several views instantiate the design: accepted if they all give the same module name,
     refused if the names differ. Each matching view must give a name, as in 3.
  5. *Superseded by D5, which applies it to every name rtlgen writes.* The name is not a legal
     SystemVerilog identifier: a name not of the simple identifier form (a letter or `_`, then
     letters, digits, `_` or `$`; IEEE 1800 5.6) is refused. Keywords are not checked yet.
  6. The containing component has no view whose `designInstantiationRef` leads to the design (it
     holds the design through a design configuration instead, which `link()` also accepts):
     refused, as design configurations are.
- **Why:** the name must be one the input states, never a guess. A guessed name gives a module
  that nothing instantiates under that name, with no error from the exporter; a refusal is loud
  and can be loosened later. Following the same view as `link()` means the name comes from the
  view that made this component the container. It is also what the input's producer intends:
  archidesc 0.3.1 says the component "names the module that HDL is generated for" and writes
  both references in one view. The containing component is needed anyway for the top-level
  ports (step 5), so requiring it costs nothing.
- **Considered:**
  1. The first view: view order in the XML means nothing. A view with a fixed name (`rtl`,
     `hierarchical`): view names are free text and differ between tools.
  2. The design's VLNV name with `.design` stripped: fits archidesc and Kactus2 naming only, and
     when two components hold the design it hides the ambiguity. The VLNV name as it is:
     `soc_a.design` is not a legal SystemVerilog identifier.
  3. The component's VLNV name with `.component` stripped: fits archidesc naming only. The view's
     or the component instantiation's name: IP-XACT names, not module names (`hierarchical`,
     `hierarchical_rtl` in the example). The design's name with `.design` stripped: the guess
     already rejected in 2. archidesc 0.3.0 writes a view with no `componentInstantiationRef`;
     refusing tells its users to upgrade instead of giving them a made-up name.
  4. The first matching view: the result would depend on the order in the file. Refusing
     whenever more than one view matches: refuses a case that is not ambiguous. An option to
     pick the view, or one module per view: nothing needs them yet.
  5. An escaped identifier (`\soc.a `): legal, but every reference needs the same spelling and
     the file name gets the bad characters. Repairing the name (bad characters to `_`): a silent
     rename, and two names can collide. Checking keywords now: the list differs between
     versions of IEEE 1800, and a keyword fails loudly at compile time, not as wrong RTL.
  6. Following the design configuration to its design: design configurations are not supported
     yet (step 8).
- **Revisit if:**
  - XactFlow changes how `link()` finds the containing component (`_instantiates_design`,
    `link/resolver.py:62-89` in 0.4.0): the lookup here copies its rule, as that function is
    private, so check they still agree on each XactFlow upgrade.
  - Design configurations are supported (step 8): accept 6. Not done: design configurations
    were left out of step 8 (D29).
  - A real input has several views instantiating the design with different module names: add
    an option to pick the view (`--option view=<name>`).
  - A keyword as a name turns out to reach users: check against the keyword list of one IEEE 1800
    version (Annex B).
  - Step 2 needs the same check for instance names: move item 5 to an entry of its own, for every
    name the exporter writes. Done: D5.

## D2. Only files rtlgen wrote are overwritten
*2026-11-18 · active · extended to every module file by D29 (2026-11-30), and to address-map
packages by D40 (2026-12-02)*

- **Decision:** every file the exporter writes starts with the line
  `// Generated by rtlgen from <design VLNV>. Do not edit.` An existing file is overwritten only
  if its first line starts with `// Generated by rtlgen`; any other existing file is refused,
  naming it. The output folder is created if it does not exist.
- **Why:** regenerating into the same folder must work, but `--output` pointed at a source
  folder must not silently destroy a hand-written `<module>.sv`. The header also tells anyone
  opening the file that it is generated, and from which design.
- **Considered:** always overwriting: simple, but loses hand-written files without a word.
  Never overwriting: every rerun would need the old file deleted first. An `overwrite` option:
  nothing needs it yet.
- **Revisit if:** the marker line changes (files with the old marker would then be refused), or
  a flow needs to replace files that rtlgen did not write.

## D3. The tests read the author's example
*2026-11-18 · active*

- **Decision:** the tests take their input from the author's example, read in place from the
  clone that `RTLGEN_EXAMPLE` names, and the files generated from it in `build/soc_a/`. Each
  refusal is the linked example changed inside the test, or a library scanned without part of
  it. A test skips, naming what is missing, when `RTLGEN_EXAMPLE` is not set or the example or
  the generated files are absent.
- **Why:** it is real input from the toolchain's author, and it needs no files in this
  repository: the example has no licence, so none of it may be copied here. The path comes only
  from the variable, so nothing in the repository depends on one machine's folders.
- **Considered:** small IP-XACT objects built in Python inside the tests: portable and ready for
  CI, but much more code, and not real input. Copies of the example's files: no licence. A
  default path to a local clone: no setup on one machine, but it ties the repository to it.
- **Revisit if:** the tests should run in CI: clone the example there and set `RTLGEN_EXAMPLE`,
  or build the inputs in Python, or use an input whose licence allows copying it.

## D4. Where an instance's module name comes from
*2026-11-19 · active · item 2 superseded by D29, item 3's refusal of a missing `moduleName` by
D28 (2026-11-30)*

- **Decision:** each instance is written as `<module> <instance name> ();`, in design order,
  where `<module>` is the `moduleName` that the instance's component gives through its view with
  a `componentInstantiationRef`. Every case where that is missing, unclear or not supported yet
  is refused.
  1. Which view gives the module name: each view with a `componentInstantiationRef`. A view with
     no reference at all (documentation, say) is ignored.
  2. A component with any view that has a `designInstantiationRef` or a
     `designConfigurationInstantiationRef` is hierarchical: refused until step 8, whichever view
     would give the name.
  3. The reference names no component instantiation, or the component instantiation has no
     `moduleName`: refused, as in D1 item 3, with a message naming the component, the instance
     and the view.
  4. No view has a `componentInstantiationRef`, or the component has no model: refused.
  5. Several views have one: accepted if they all give the same module name, refused if the
     names differ. Each must pass 3, 6 and 7.
  6. `language`: `systemverilog`, compared ignoring case and surrounding spaces, is accepted, and
     so is a missing or empty `language`. Any other language (`verilog`, `vhdl`, ...) is refused.
  7. `isVirtual` true: refused. IEEE 1685-2022 says such a component "shall not be netlisted",
     and what that means for its connections is not decided yet.
  8. The module name must be a legal identifier (D5).
- **Why:** as in D1, the name must be one the input states, never a guess, and a refusal can be
  loosened later. The view with a `componentInstantiationRef` is where IP-XACT puts the module,
  so the top (D1) and the instances follow one rule. Refusing hierarchical components leaves
  step 8 free to decide how sub-designs are generated, and costs nothing on the example, which
  has none. rtlgen considers only SystemVerilog input files and always writes SystemVerilog, so
  any other stated language is refused. `language` is optional in IEEE 1685-2022, so leaving it
  out is not refused. No input at hand sets `isVirtual`, so refusing it costs nothing either.
- **Considered:**
  1. The view named `rtl`: view names are free text, and the example's are `rtl_view`, so it
     would refuse the example. The first view: a silent guess when a component has several.
  2. Instantiating a hierarchical component by its `moduleName` and expecting its RTL from
     elsewhere (a separate rtlgen run): a missing module would fail loudly at build time, but
     it fixes how step 8 works before step 8.
  6. Accepting `verilog` as well: rtlgen is SystemVerilog only. Refusing a missing `language`:
     chosen first, then dropped the same day: the element is optional, and Croc leaves it out on
     all 20 of its component instantiations. Not checking `language`: a VHDL leaf would be
     written as SystemVerilog and found only when the build fails.
  7. Leaving a virtual instance out, as the standard says: from step 4 on, connections to it
     would point at nothing. Ignoring `isVirtual`: wrong RTL with no error.
- **Revisit if:**
  - Hierarchy is supported (step 8): accept 2. Done: D29.
  - Real SoCs (step 9): Didactic writes `Verilog` on its 30 component instantiations, so 6
    refuses Didactic. Decide again then. Dropped 2026-11-27: Didactic is no longer a step 9
    input.
  - A real input sets `isVirtual`: decide what a virtual instance means for its connections (7).
  - A real input has a component whose views give different module names: an option to pick the
    view, or the view a design configuration chooses (step 8). Still open: design
    configurations were left out of step 8 (D29).

## D5. Every name rtlgen writes is a simple identifier
*2026-11-19 · active · names added for step 4 (2026-11-24), 5 (2026-11-25), 6 (2026-11-26) and 7
(2026-11-27)*

- **Decision:** every name the exporter writes into SystemVerilog must be a simple identifier: a
  letter or `_`, then letters, digits, `_` or `$` (IEEE 1800 5.6). Any other name is refused,
  with a message saying which name it is and where it comes from. Keywords are not checked yet.
  This replaces D1 item 5. From step 2 it covers the module name (D1), each instance's module
  name (D4) and each instance name; from step 3 each module parameter name (D6); from step 4
  each ad hoc connection name, which names its net (D9), and each port name in an instance's
  port list (D10); from step 5 each top port name in the module header (D14); from step 6 each
  bus net name (D18) and each physical port in a port map (D20); from step 7 each unused wire
  (D23 item 5), built from names already checked. Later steps add their names here, not a rule
  of their own.
- **Why:** one rule in one place: a new kind of name needs no new decision, and copies of a rule
  cannot drift apart. The reasons against escaped identifiers, repairing names and checking
  keywords are those of D1 (considered, 5).
- **Considered:** the rule repeated in each decision (D1 item 5, then a copy in D4, and one in
  every later step): the same text many times over.
- **Revisit if:** a keyword as a name turns out to reach users: check against the keyword list of
  one IEEE 1800 version (Annex B).

## D6. Which module parameters are written
*2026-11-19 · active*

- **Decision:** an instance whose component instantiation (D4) has module parameters is written
  as `<module> #( ... ) <instance name> ();`, with one `.<name>(<value>)` per line for every
  module parameter, in the instantiation's order, each with its value in this design (D7).
  What rtlgen cannot write correctly is refused.
  1. Which module parameters: all of them, overridden or not. An instantiation with none is
     written as in D4, without `#( ... )`.
  2. Overrides: each `configurableElementValue` the design gives the instance replaces the value
     of the component parameter its `referenceId` names, and only the value: the parameter's
     limits stay. An override naming no parameter of the component is refused. That also
     refuses an override naming a module parameter directly, which SCR 5.3 forbids.
  3. An override of a parameter with `resolve="immediate"` is applied, not refused: SCR 5.28 is
     XactFlow's to check.
  4. Several views that D4 accepts: their instantiations must give the same parameter lines,
     compared once the values are worked out, or they are refused.
  5. `usageType`: only `typed` maps to a SystemVerilog module parameter (IEEE 1685-2022
     Tables 4 and 5). `nontyped` and `runtime` are refused for now. A missing `usageType` is
     `typed`, the schema's default and what ipxact-compiler gives.
  6. Names: each module parameter name must be a legal identifier (D5). A name given twice in
     one instantiation is refused (IEEE 1685-2022 6.15.6.2 b); SystemVerilog does not allow a
     parameter connected twice either.
  7. Limits and choices: rtlgen adds no checks of its own. The Semantic Consistency Rules are
     XactFlow's to implement. The evaluator's own minimum and maximum check, for number types
     only, still runs on every value rtlgen works out (D7).
- **Why:** a module parameter that is not overridden still configures the module, and the
  component's value for it may differ from the default in the RTL, so every one is written.
  rtlgen refuses only what it cannot write correctly: a check that would not change the output
  belongs in XactFlow, where every exporter gets it. The standard does not say which module
  parameters an exporter writes; 6.15.6.2 calls a module parameter "a name-value pair used to
  configure the model of this component instance".
- **Considered:**
  1. Writing only the overridden module parameters: a bet that every value in the component
     equals the default in the RTL.
  3. Refusing an override of an immediate parameter: a check that changes nothing in the
     output.
  4. Picking one of the views when their parameters differ: a silent guess, as in D4 item 5.
  5. Reading a missing `usageType` as `nontyped`, as one reading of the standard's text does:
     the schema says `typed`.
  7. Checking `minimum`, `maximum` and `choices` in rtlgen: a second copy of XactFlow's rules.
- **Revisit if:**
  - ipxact-compiler keeps both of an override given twice: today it keeps one, so rtlgen
    cannot see the duplicate.
  - A real input uses `nontyped` or `runtime` (5), or overrides a module parameter directly, as
    the example in IEEE 1685-2022 C.6 does despite SCR 5.3 (2).
  - XactFlow checks overrides against the component itself: the check in 2 can go.

## D7. How a module parameter's value is written
*2026-11-19 · active · item 5 amended for package names by D31 (2026-12-01); item 2 amended for
values wider than 32 bits by D37 (2026-12-02)*

- **Decision:** a value that refers to no parameter is written exactly as the XML has it. A
  value that refers to a parameter is worked out by XactFlow's evaluator and written as a plain
  decimal number.
  1. Refers to no parameter: once strings, based literals (`8'hA5`, `'1`), numbers (`1e5`) and
     `$` functions (`$clog2`) are set aside, no name is left. Written as it stands, with
     surrounding spaces trimmed: `"fast"`, `8'hA5`, `1e5`, `$clog2(256)`.
  2. Refers to a parameter: a bare name (`BAUDRATE`) or an expression with one (`BAUDRATE*2`,
     `$clog2(BAUDRATE)`). Worked out with `xactflow.evaluate()` and written in decimal: `9600`,
     `19200`, `14`.
  3. A name can only mean a parameter of the instance's own component, with the design's
     overrides in place (D6 item 2). The design's parameters are refused (D8). The component's
     instantiation parameters, and module parameters with a `parameterId`, are not reached.
  4. A parameter with no `type` (the schema's default is `string`) or `type="string"`, whose
     value is a number, is used as that number, as XactFlow's evaluator does. A real string
     reached through a parameter is refused.
  5. A value the evaluator cannot work out (an unknown name, a syntax error, a string, an array,
     `$ipxact_*`, a circular reference, a value outside its limits) is refused, with a message
     naming the instance, the module parameter, its text and the evaluator's reason.
- **Why:** the component's parameters are not names in the generated module, so a value that
  refers to one cannot be copied into the SystemVerilog: it has to be worked out. XactFlow's
  evaluator is the one all exporters share, so rtlgen gets its fixes and has no evaluator of its
  own. Its public `evaluate()` returns only the number, with no width, so plain decimal is what
  rtlgen can write. A value with no parameter in it is kept as written: copying it cannot be
  wrong, and working it out could lose what the author wrote, such as a width or a base.
- **Considered:**
  2. Writing every value as the XML has it, following only bare names and refusing every
     computed value (`BAUDRATE*2`): no evaluator. Chosen first, then replaced the same day.
     Writing a worked-out number with a width (`32'd19200`): `evaluate()` gives no width.
  4. Reading a parameter with no `type` as a string, as the schema's default says: the
     example's parameters have no `type`, so the UART would be refused.
- **Revisit if:**
  - Real SoCs (step 9) have derived values that the evaluator works out differently from
    SystemVerilog: its width and sign rules are simpler.
  - An untyped RTL parameter (`parameter P = 8'hFF`) takes its width from the value it is given:
    a plain decimal changes that width.
  - The evaluator gives widths, strings or arrays.
  - A syntax error in an override is reported with the module parameter's text, not the
    override's: give the override's text when that misleads.

## D8. The top's own parameters wait for step 8
*2026-11-19 · active · extended to every generated module by D29 (2026-11-30)*

- **Decision:** the generated module has no parameters of its own. A top that has any is
  refused until step 8.
  1. The design has `<parameters>`: refused.
  2. A component instantiation that D1 takes the module name from has module parameters:
     refused.
  3. The containing component's own `<parameters>` are accepted: nothing is written from them,
     and with 1 refused, no value can reach them (D7 item 3).
- **Why:** writing `module <name> #(parameter ...)` means deciding how a parameter is declared
  (its type and default), and whether an instance's value that refers to a top parameter is
  written as that name or worked out (D7). Both belong to hierarchy (step 8), where a generated
  module is itself instantiated with values. Without the refusal, a value that refers to a
  design parameter would be worked out against the instance's component only, and could
  silently find a parameter of the same name there. The example has none of these, so the
  refusal costs nothing.
- **Considered:** writing the top's parameters now, as declarations: decides step 8 before
  step 8, and reopens D7.
- **Revisit if:** hierarchy is supported (step 8). Decided again in D29 item 3: still refused,
  now at every level, until a real input passes parameter values down.

## D9. One wire per ad hoc connection, named after it
*2026-11-24 · active · items 2 and 4 extended to top ports by D15 and D16 (2026-11-25); item 2 by
bits since D23 (2026-11-27)*

- **Decision:** each ad hoc connection between instances becomes one net, named after the
  connection, and each of its ports is connected to it.
  1. Form: `wire <name>;` for one bit, `wire [W-1:0] <name>;` wider (D12), one per line, in
     design order, before the instances and followed by a blank line. Each port of the
     connection is written `.<port>(<name>)` in its instance's port list (D10).
  2. Connections that share a port (the same port of the same instance, directly or through
     other connections) are one net, named after the first of them in design order. A port
     listed twice is written once.
  3. Every net is a `wire`, so any mix of directions is accepted, several drivers and inouts
     included.
  4. Names: the connection name must be a legal identifier (D5). A net with the same name as an
     instance is refused. Two connections with the same name are refused: IEEE 1685-2022 7.5.2
     requires the names to be unique.
- **Why:** the connection's name is what the author wrote, so the RTL reads like the design.
  Merging: IEEE 1685-2022 does not say what a port in two ad hoc connections means. 7.5.2 asks
  only for unique names and at least one port reference, 7.6.2 calls a connection's port
  references "the full set of pins and ports involved in a single ad-hoc connection", and no
  Semantic Consistency Rule covers it. But archidesc writes one connection per `connect()`
  call, so a driver wired to several inputs is one port in several connections: the example
  does this for `clk_i` and `rst_ni`. A SystemVerilog port takes one expression, so the
  connections can only be one net. `wire`: slang refuses two drivers on a `logic` ("cannot have
  multiple continuous assignments to variable") and an inout on one ("only nets are allowed");
  both are legal on a `wire`. Names: a net and an instance share the module's namespace
  (Verilator: "Instance has the same name as variable"; slang: "redefinition"). `xactflow link`
  0.4.1 keeps only the last of two connections with one name, with no diagnostic, so rtlgen
  reads the names from the design as written.
- **Considered:**
  1. A net named after its driver, `<instance>_<port>`: an invented name, it needs exactly one
     driver, and it clashes with the example's top port `uart_tx_o`. A net per port and an
     `assign` per connection, as the old exporter did: more lines, and net names the design
     does not have. The cost accepted: bit ranges (step 7) become concatenations in port
     lists.
  2. Refusing a port in two connections: chosen first, then replaced the same day, once
     archidesc's fan-out showed it would refuse ordinary designs.
  3. Refusing several drivers and inouts on a net: both are legal on a `wire`, so it would
     refuse designs that SystemVerilog accepts. A `wire` only for nets with several drivers or
     an inout, `logic` elsewhere: a rule about directions for no gain in the output.
  4. Renaming a net that clashes with an instance (adding `_net`, as the old exporter did):
     an invented name, which can clash again.
- **Revisit if:**
  - Top-level ports (step 5): connections that share only a top port (the example's `clk_i` is
    in five) must become one net through it. Done: D15.
  - Bit ranges (step 7): one port in several connections with different bits is the normal case
    there, so merging by whole port no longer fits. Done: D23.
  - The IEEE 1685 working group says what a port in two ad hoc connections means.
  - `xactflow link` reports duplicate connection names.

## D10. Ports in the component's order
*2026-11-24 · active · "only connected ports are listed" superseded by D21 (2026-11-27)*

- **Decision:** an instance with connected ports is written `<module> <instance name> ( ... );`,
  with one `.<port>(<net>)` per line, four spaces deep, in the order of its component's ports
  (`model.ports`). Only connected ports are listed. Each port name must be a legal identifier
  (D5).
- **Why:** the order then matches the module's own port list, so the two can be read side by
  side, and it does not change when the design lists its connections in another order.
- **Considered:** the order of the connections in the design: the port list would follow how
  the design happens to be written.
- **Revisit if:** unconnected ports (step 7) are written too. Done: D21.

## D11. Connections to top ports wait for step 5
*2026-11-24 · superseded by D15 (2026-11-25)*

- **Decision:** an ad hoc connection with an `externalPortReference` is left out, with no
  message, until step 5. So is every connection merged with it (D9 item 2). The instance ports
  it would connect are left out of their port lists.
- **Why:** top-level ports are step 5. 20 of the example's 22 ad hoc connections reach a top
  port (`clk_i`, `rst_ni`, the UART, GPIO and JTAG pins), so refusing would refuse it. The
  generated module has no ports yet, so the missing connections are plain to see, not hidden.
- **Considered:** refusing such connections: refuses the example until step 5. Writing the
  instance side as a net of its own: a net that goes nowhere.
- **Revisit if:** top-level ports are written (step 5). Done: D15.

## D12. Ports on a net have the same width and bit order
*2026-11-24 · active · extended to top ports by D16 (2026-11-25), to bus nets by D19 (2026-11-26);
item 3 superseded by D23 (2026-11-27); items 3 and 4 on bus nets by D26 (2026-11-30); the width
check on ad hoc nets left to XactFlow by D42 (2026-12-02)*

- **Decision:** all ports on a net must have the same width and the same bit order. The net is
  declared `[W-1:0]`, or with no range for one bit.
  1. Bounds are worked out for each instance with `xactflow.evaluate()`, with the design's
     overrides in place: `[BAUDRATE/1200-1:0]` with `BAUDRATE` 9600 is 8 bits.
  2. Bounds that differ but give the same width (`[15:8]` and `[7:0]`) are accepted:
     SystemVerilog connects them bit by bit, left to right.
  3. Different widths are refused: part selects wait for step 7.
  4. Opposite bit orders (`[7:0]` with `[0:7]`) are refused.
  5. A port with several vectors, or a bound that cannot be worked out, is refused, naming it.
- **Why:** SystemVerilog pads or cuts a port connected to a net of another width, with at most
  a lint warning, so a width mismatch would give wrong RTL with no error from rtlgen. With
  opposite bit orders, SystemVerilog joins bit 7 of one port to bit 0 of the other; whether
  that is what IEEE 1685 means was not checked, so it is refused rather than guessed.
- **Considered:** accepting opposite bit orders, connected left to right as SystemVerilog does:
  a guess about the standard.
- **Revisit if:** part selects are supported (step 7), or the standard's bit mapping for
  opposite orders is checked. Done: D23 for ad hoc nets, where item 4 stays; D26 for bus nets,
  where the standard defines the mapping.

## D13. What rtlgen cannot wire yet is refused
*2026-11-24 · active · extended to top ports by D17 (2026-11-25), to buses by D20 (2026-11-26);
items 4 and 6 superseded by D23 and D22 (2026-11-27); item 2 amended for packed structs by D32
(2026-12-01)*

- **Decision:** an ad hoc connection with any of these is refused, with a message naming the
  connection and, for 1 to 5, the port and its instance:
  1. a `phantom` port: it is not in the module, so there is nothing to connect;
  2. a port that is not a wire port (transactional or structured);
  3. a port with array dimensions (`<arrays>`);
  4. a `partSelect`;
  5. a `subPortReference`;
  6. a `tiedValue`.
- **Why:** before these checks, rtlgen ignored 3 to 6 and wrote wrong RTL with no error: a tie
  lost, a whole port wired where only part of it was meant; 2 crashed. rtlgen refuses what it
  cannot write correctly instead of writing something wrong. Tie-offs and bit ranges are
  step 7.
- **Considered:** leaving a phantom port out of its net with no message: the connection would
  lose an end silently.
- **Revisit if:** tie-offs and bit ranges are supported (step 7: 4 and 6), or a real input
  (step 9) has structured, transactional or array ports, or sub-ports. Done for 4 and 6: D23,
  D22. Triglav has ad hoc connections to structured ports (step 9).

## D14. The module's ports are the containing component's
*2026-11-25 · active*

- **Decision:** the module declares every port of the containing component (D1), connected or
  not, in the component's order (`model.ports`).
  1. Form: an ANSI header, one port per line, two spaces deep: `<direction> wire <range> <name>`,
     such as `input wire [15:0] gpio_i`, with no range for one bit. `in`, `out` and `inout`
     give `input`, `output` and `inout`.
  2. Range: the component's own bounds, worked out with its parameters and written as they
     come: `[16:1]` stays `[16:1]` and `[0:7]` stays `[0:7]`.
  3. A phantom port is not in the module, so it is left out.
  4. A component with no ports, or only phantom ones, gives `module <name>;`, as before step 5.
  5. Each name must be a legal identifier (D5). D16 and D17 hold the checks.
- **Why:** the component is how the rest of the world sees the module. A parent design (step 8)
  or a hand-written top wires the component's ports, and the ports that bus interfaces reach
  (step 6) come through port maps, not `externalPortReference`s. Taking only the ports a
  connection reaches would drop those without a word, and the port list would change whenever
  a connection inside changed. `wire` for the reasons of D9: several drivers and `inout` are
  legal on it, and it does not depend on `` `default_nettype ``. The component's own bounds keep
  bit 1 of the IP-XACT bit 1 of the RTL. A phantom port is, by IEEE 1685, in the IP-XACT but not
  in the HDL. In the example: 12 ports, 8 inputs and 4 outputs, all 1 bit or `[15:0]`.
- **Considered:**
  1. Only the ports an `externalPortReference` reaches: drops spare pins and bus-interface ports
     silently, and the module no longer matches its component.
  2. An ANSI header with no type (`input [15:0] gpio_i`): fails under
     `` `default_nettype none ``. The non-ANSI style, names in the header and declarations in
     the body: twice the lines, for nothing in SystemVerilog.
  3. Every range as `[W-1:0]`, as D12 does for nets: `[16:1]` would become `[15:0]`, and the bit
     numbers would no longer match the component's. The bounds as expressions
     (`[DATA_W-1:0]`): needs the top's own parameters, which D8 refuses.
  4. Refusing a component with a phantom port: refuses a valid component. Writing a net that
     reaches a phantom top port as an internal wire: a guess at what the standard means.
  5. Always `module <name> ();`: the `()` adds nothing.
- **Revisit if:**
  - Bus interfaces (step 6): their ports are already declared here; D16's "reached" must count
    them. Done: no change yet, as D20 item 2 refuses `hierInterface`s until step 8. Done for
    step 8: D30.
  - The top's own parameters are supported (step 8): bounds may then be written as expressions.
    Not yet: D8 still holds (D29 item 3).
  - A real input (step 9) uses phantom top ports, for example to pass a bus interface through.

## D15. A connection to a top port is wired to the port
*2026-11-25 · active · supersedes D11; extended to top-port slices by D24 and to bus interfaces
of the top by D30 (2026-11-30)*

- **Decision:** a net that reaches a top port is that port: its instance ports are written
  `.<port>(<top port>)`, and no `wire` is declared for it, as the module header declares it
  (D14).
  1. Connections that share a top port are one net, as connections that share an instance's
     port are (D9 item 2): `clk_i`'s five connections in the example are one net.
  2. The net takes the top port's name. Its connections' names are not written, so they are not
     checked (D5).
  3. A net that reaches two different top ports (a pass-through) is refused, naming the ports.
- **Why:** this is how a hand-written top reads. Merging on the top port is needed because
  archidesc writes one connection per `connect()` call, so the clock reaches five instances
  through five connections. It also matters for the checks: a top output can be driven through
  one connection and read through another, and only the whole net shows the driver (D16). With
  two top ports, the net would need two names: an `assign` needs a direction, so it cannot join
  two inputs, two outputs or an `inout`, and `alias` (IEEE 1800 10.11) is not taken by Yosys and
  only partly by Verilator. The example has no pass-through, so the choice waits for one.
- **Considered:**
  1. One `wire` per connection, named after it, and an `assign` to the top port: five wires and
     five `assign`s for one clock, and no way to write an `inout`.
  2. For two top ports: `assign <output> = <input>;`, or `alias`, as above.
- **Revisit if:** a real input (step 9) has a pass-through between top ports; bit ranges (step 7)
  make merging by whole port wrong, as for D9. Done: D24.

## D16. Checks at top ports
*2026-11-25 · active · item 1 extended to bus nets by D19 (2026-11-26); items 3 and 4 by bits since
D24, and to bus interfaces of the top by D30 (2026-11-30)*

- **Decision:** on top of D14 and D15:
  1. Names: a top port with the same name as an instance is refused, and so is a net named
     after its connection (D9) with the same name as a top port. A phantom top port is not in
     the module, so it clashes with nothing.
  2. Widths: D12's rule, with the top port counted as one more port on its net. Same width and
     bit order are needed; `[16:1]` on the top port against `[15:0]` on an instance is accepted.
  3. Directions, on the whole net (D15 item 1):
     - an instance output on the net of a top input is refused;
     - a top output with no instance output or `inout` on its net is refused, and so is a top
       output that no connection reaches;
     - a top `inout`, and an instance `inout` on a top input, are accepted.
  4. A top input or `inout` that no connection reaches is accepted: it is declared and not used.
- **Why:** names: ports, nets and instances share the module's namespace. For a top port named
  like an instance, Verilator stops with "Non-interface used as an interface" and slang only
  warns ("redefinition"), so the file could get through one tool. Widths: SystemVerilog pads or
  cuts silently, as in D12. Directions: an instance output on a top input drives a net that is
  driven from outside the module; Verilator stops with `ASSIGNIN` and slang says nothing. An
  undriven top output floats at `z`, with only an `UNDRIVEN` warning from Verilator `-Wall` and
  nothing from slang: wrong RTL with no error. Writing it correctly needs a value, from a
  `tiedValue` or the port's `<drivers>`, which waits for step 7, so it is refused rather than
  guessed. An unused input needs no value: the module ignores the pin, as the design says, with
  only `UNUSEDSIGNAL` from Verilator `-Wall`. Spare pins and test inputs are common in real tops.
- **Considered:**
  1. Renaming a net that clashes (adding `_net`): rejected in D9 for the same reasons.
  2. Requiring the top port's bounds to match exactly: refuses `[16:1]` against `[15:0]`, which
     SystemVerilog connects correctly.
  3. Any mix of directions, as on internal nets (D9 item 3): a driven input then fails later in
     Verilator, and an undriven output passes silently. Refusing only the driven input: an
     undriven output passes silently.
  4. Refusing an unreached input: refuses designs with spare pins, though nothing wrong is
     written.
- **Revisit if:**
  - Bus interfaces (step 6): ports reached through a hierarchical interconnection count as
    reached, and their drivers as drivers. Done: no change yet, as D20 item 2 refuses
    `hierInterface`s until step 8. Done for step 8: D30.
  - Tie-offs and default drivers (step 7): an undriven output with a `tiedValue` or a
    `<drivers>` default can be written. Done: D22, through a `tiedValue` only, as an output has
    no `<drivers>` default (SCR 6.23).

## D17. What rtlgen cannot write at a top port is refused
*2026-11-25 · active · item 3 superseded by D22 (2026-11-27), item 2's `partSelect` by D24
(2026-11-30); items 1 and 2 amended for packed structs by D32 (2026-12-01)*

- **Decision:** the refusals of D13, for the top-port end:
  1. When declaring any top port, connected or not (D14): a port that is not a wire port, one
     with `<arrays>`, or one with several vectors.
  2. At an `externalPortReference`: a phantom top port (D14 item 3), a non-wire port, a
     `partSelect` or a `subPortReference`. Each message names the connection and the port.
  3. A `tiedValue` on any connection of a net that reaches a top port: D13 item 6 now covers
     these connections, since D11's skip is gone.
- **Why:** without 2, a `partSelect` or `subPortReference` on the top-port end would be ignored
  and the whole port wired: wrong RTL with no error. 1 is needed because D14 declares every
  port, so one rtlgen cannot write would otherwise reach the header.
- **Considered:** skipping an unsupported top port that nothing connects instead of refusing
  it: drops a port from the module silently, against D14.
- **Revisit if:** part selects and tie-offs are supported (step 7), or a real input (step 9) has
  structured, transactional or array top ports. Done for step 7: D22, D24.

## D18. One wire per logical port of a bus interconnection
*2026-11-26 · active · item 2's width superseded by D26 (2026-11-30)*

- **Decision:** an interconnection between two instances' bus interfaces becomes one net for
  each logical port that both ends map, and each end's physical port is connected to it.
  1. Name: `<interconnection>_<logical port>`, both as written in the XML: `cpu_to_bus_PADDR`.
     D19 item 4 holds the name checks.
  2. Form: a `wire`, as in D9 item 1, with the width of D12 (D19 item 2). Each physical port is
     written `.<port>(<net>)` in its instance's port list, in the component's order (D10).
  3. Place: after the ad hoc wires, grouped by interconnection in design order. Each group
     starts with a blank line and `// <interconnection>`, and its wires follow the port-map
     order of the interconnection's first end.
  4. The port maps come from the bus interface's one `abstractionType` (D20 item 3).
- **Why:** a hand-written top wires a bus the same way: one signal per logical port, each port
  connected straight to it, as for ad hoc nets, with no `assign`. The name is unique in the
  module as long as interconnection names are (D19 item 4), and it leads back to the XML
  element. The comment does the same for each group: the example adds 50 bus wires
  (5 interconnections, 10 logical ports each), and a flat block of 50 lines is hard to scan.
  In the example the module then has 52 wires, every APB port is connected, and Verilator
  `-Wall` gives no warning on `soc_a.sv`.
- **Considered:**
  1. A net for each physical port, joined by an `assign`: two names and an `assign` per logical
     port, and no way to write an `inout`.
  2. Names in lower case (`cpu_to_bus_paddr`): reads like usual RTL, but two logical ports that
     differ only in case would share a name. The initiator's port name (`paddr_o`): two
     instances of one component have the same port names, so their nets would clash.
  3. One flat block of wires with no comments: hard to scan. Wires sorted by name: mixes ad hoc
     and bus wires and loses the design's order.
- **Revisit if:** broadcast, `hierInterface` or monitor interconnections are supported (D20),
  or bit ranges (step 7) map parts of logical ports. Done for bit ranges: D26.

## D19. Checks on bus nets
*2026-11-26 · active · extends D12 and D16 item 1 to bus nets; item 1 superseded by D25, items 2 and
5 by D26 (2026-11-30)*

- **Decision:** on top of D18:
  1. Both ends map the same logical ports: a logical port that one end maps and the other does
     not is refused, naming the interconnection, the logical port and the end that lacks it.
  2. Widths: D12's rule on the two physical ports, each worked out with its own instance's
     parameters. The abstraction definition's width is not checked.
  3. Directions: one `out` and one `in`, or an `inout` on either side. Two inputs (nothing
     drives the net) and two outputs (two drivers) are refused.
  4. Names: each net name must be a legal identifier (D5). A net with the same name as a top
     port that is not phantom, an instance, an ad hoc net or another bus net is refused, and so
     are two interconnections with the same name.
  5. A port that is on a bus net and in an ad hoc connection is refused, naming the port, the
     bus net and the connection. A port of a bus interface that no interconnection uses can
     still be wired ad hoc.
- **Why:**
  1. Leaving the mapped port open can leave an input undriven with no error, and driving it from
     the abstraction definition's default value is a tie-off (step 7). Before this check,
     rtlgen read only the first end's port maps, so a logical port that only the second end
     mapped was dropped without a word.
  2. SystemVerilog pads or cuts silently, as in D12. With no `logicalRange` or `partSelect`
     (D20 item 4), two ports of one width carry the logical port bit for bit, so checking them
     against the abstraction definition adds nothing to the RTL: it would validate the XML,
     which is not the exporter's job.
  3. A bus net has exactly two ends, so two inputs always float and two outputs always fight,
     unlike the ad hoc nets of D9 item 3, where other ports may drive the net. The modes are
     checked in D20 item 2.
  4. Ports, nets and instances share the module's namespace (D16). xactflow's `link()` does not
     report two interconnections with one name; their nets would clash with a message naming
     the same interconnection twice.
  5. Each instance port is connected once, `.<port>(<net>)`, so one of the two would have to
     win, or the nets would have to merge. Before this check, the bus net won silently.
- **Considered:**
  1. Leaving the port open; driving it from the abstraction definition's default value.
  2. Checking each port against the abstraction definition's width: needs the abstraction
     definition loaded and its width worked out for each mode. Sizing the net to the narrower
     port: SystemVerilog pads or cuts (D12).
  3. Any mix of directions, as on ad hoc nets: an undriven or doubly driven net passes
     silently. Checking each direction against the abstraction definition's direction for its
     mode: needs the abstraction definition, and on a two-end net it rarely catches more.
  5. Merging the bus net and the ad hoc net: a bus net could then have more than two ports and
     reach a top port, which needs new rules for its name (D18) and its directions (item 3).
     Letting one of them win silently: drops a connection the design asks for.
- **Revisit if:** tie-offs and default values are supported (step 7: item 1), part selects
  (step 7: item 2), or a real input (step 9) wires a bus port ad hoc as well (item 5). Done for
  step 7: D25, D26. Triglav taps two bus outputs ad hoc (D26, step 9).

## D20. What rtlgen cannot wire on a bus yet is refused
*2026-11-26 · active · extends D13 to bus interconnections; item 3's `excludePorts` and item 4's
`isInformative` superseded by D27, item 4's `logicalRange`, `partSelect` and repeated maps by D26,
item 2's `hierInterface` by D30 (2026-11-30)*

- **Decision:** refused, with a message saying where it sits:
  1. In the design: a `monitorInterconnection`.
  2. In an interconnection: a `hierInterface` (a bus interface of the top); more than two
     active interfaces, even when the bus definition allows broadcast; any pair of modes other
     than an initiator with a target (mirrored, system and monitor modes, two initiators).
  3. At each end: a bus interface with no `abstractionType` or with several; `excludePorts`.
  4. In each port map: `isInformative`, `logicalTieOff`, `invert`, `logicalRange`, `partSelect`,
     a `subPortReference`; a logical port mapped twice, or a physical port mapped twice; a
     physical port the component does not have (SCR 2.19, which xactflow does not check); a
     physical port whose name is not an identifier (D5), that is not a wire port, that is
     phantom, or that has `<arrays>`, as D13 refuses for ad hoc connections.
- **Why:** each needs a rule the example does not exercise, and ignoring it would write wrong RTL
  with no error. Ignoring `excludePorts` or `isInformative` wires ports the design leaves out;
  ignoring `invert` drops the inversion; ignoring `logicalTieOff` loses the tie; a port mapped
  twice keeps only its last map. Several `abstractionType`s are one per view, and picking one
  needs views (step 8). A `hierInterface` is hierarchy (step 8): until then D14 and D16 stay as
  they are, so a top output that only a top bus interface would reach is refused as unreached.
  Broadcast: SCR 2.17 allows more than two ends only on a broadcast bus, and what the targets
  drive back would have several drivers, which D19 item 3 refuses. Modes: IEEE 1685 also allows
  an initiator with a mirrored initiator, a target with a mirrored target and a system with a
  mirrored system (SCR 2.4 to 2.9); the example has only initiators with targets.
- **Considered:**
  1. Handling `isInformative` and `excludePorts` now by leaving those logical ports out: the
     physical ports they leave open hit D19 item 1 or wait for step 7 anyway.
  2. Broadcast nets, one net per logical port joining every end: needs a direction rule for
     what the targets drive back.
  3. `hierInterface`s now, each instance port wired straight to the top port as in D15: needs
     the top's port maps and the rules for hierarchical modes, with no example to test them.
- **Revisit if:** tie-offs and bit ranges are supported (step 7: `logicalTieOff`,
  `logicalRange`, `partSelect`, `isInformative`, `excludePorts`), hierarchy and views (step 8:
  `hierInterface`, several `abstractionType`s), or a real input (step 9) uses mirrored or system
  modes, broadcast, `invert` or monitor interconnections. Done for step 7: D26, D27;
  `logicalTieOff` stays refused (D25). Done for step 8: D30 (`hierInterface`); several
  `abstractionType`s stay refused, as views were left out of step 8 (D29).

## D21. Open instance ports
*2026-11-27 · active · supersedes D10's "only connected ports are listed"; item 3 amended for
packed structs by D32 (2026-12-01)*

- **Decision:** an instance port that no connection reaches is an open port.
  1. An open output or `inout` is written `.<port>()`, among the connected ports, in the
     component's order (D10).
  2. An open input is refused, naming the port and its instance: it would float. A `tiedValue`
     fixes it (D22): a value, `default` or `open`. A port's own `<drivers>` default is not
     applied by itself.
  3. A phantom port is left out, as it is not in the module. A port that is not a wire port, or
     that has `<arrays>`, is refused.
  4. A bus interface with `connectionRequired` that no interconnection uses is refused, naming
     the instance and the bus interface.
- **Why:** the instance then lists every port of its module, and an open output reads as open on
  purpose, not forgotten. Verilator `-Wall` warns `PINCONNECTEMPTY` on `.<port>()` and
  `PINMISSING` on a port left out; slang warns `empty-input-connection` or
  `unconnected-input-port`; neither stops. An open input floats at `z`: wrong RTL with at most a
  warning. IEEE 1685-2022 7.5.5 Rule C (p.177, and Table C.2 in C.31) says "a pin is not
  considered connected from a component to its default value unless it appears in an ad hoc
  connection as tiedValue == default", so a port's default is applied only through a tie. 6.7.1.2
  e (p.72): with `connectionRequired`, a bus interface "shall be connected to another interface
  for the integration to be valid", and xactflow does not check it (SCR 2.15).
- **Considered:**
  1. Leaving open ports out: Verilator `PINMISSING`, and the instance no longer shows its
     module's ports. A `// unconnected` comment on each: noise.
  2. Driving an open input from its port's `<drivers>` default: Rule C says it is not.
  4. Leaving `connectionRequired` to xactflow: it does not check it.
- **Revisit if:** xactflow checks SCR 2.15 (item 4).

## D22. Tie-offs
*2026-11-27 · active · supersedes D13 item 6 and D17 item 3*

- **Decision:** an ad hoc connection with a `tiedValue` ties each port it names, and makes no net.
  1. Form: the constant goes straight into the port connection, `.spare_i(1'b0)`. A top output is
     driven by `assign <port> = <constant>;`, after the wires.
  2. Literal: sized to the port, in hex for several bits (`16'hff`, no padding) and in binary for
     one (`1'b0`).
  3. Ports: an instance input or a top output may be tied to a value. An instance output or
     `inout`, a top input or a top `inout` is refused.
  4. `open`: accepted on every port, which is left open on purpose: an instance port is written
     `.<port>()`, inputs included; a top input is unused; a top output is declared and not
     driven.
  5. `default`: each port's own default value, the `defaultValue` of its one driver, worked out
     with its instance's parameters and written as in 2. Refused: a port with no default value
     (SCR 6.25; every output, SCR 6.23), a `clockDriver` or `singleShotDriver`, several drivers,
     a driver with a range or `viewRef`s.
  6. A tied port that another connection reaches is refused, naming both: another ad hoc
     connection, a second tie, a bus net, or an instance that drives a tied top output. To tie
     several ports, list them in one tied connection.
  7. Value: a whole number from 0 to 2^W-1, for the port's W bits, worked out with the design's
     parameters; or bare lower-case `open` or `default`. Refused, naming the connection, the
     value and the width: too big, negative, not whole, a fill literal (`'0`, `'1`), or what
     cannot be worked out (`x`, `z`, `"open"`, `Open`).
- **Why:** 7.5.2 b (p.176): a `tiedValue` is a number, `default` ("the default value defined in
  the port declaration") or `open` ("intentionally left open"); SCR 14.1: an unsigned bit vector
  sized to the port slice. Annex I (p.739) writes `open` and `3'h2` bare. A constant in the port
  connection reads like hand-written RTL and needs no name. A value on an output or a top input
  would fight its driver: Verilator `PORTSHORT` or `ASSIGNIN`, slang "expression is not
  assignable". E.3.7 (pp.326-327): an expression sees only the parameters of its own document,
  here the design. Strict values: SystemVerilog would cut a value that does not fit without a
  word, and xactflow reads `'1` as 1 where SystemVerilog means all ones. xactflow's
  `linked.ad_hoc_connections` leaves out a connection that reaches no instance port, such as a
  tied top output, so rtlgen reads the connections from the design.
- **Considered:**
  1. A wire named after the connection, or a wire and an `assign`: a name for a constant.
  2. Sized decimal; fill literals.
  3. Ties on inputs only: a top output could not be given a value.
  4. Refusing `open` on a top output: the standard allows it.
  6. Merging the tie into the net it shares a port with; allowing the same value twice: two
     expressions for one port.
  7. Cutting a value to the port's width, as SystemVerilog does.
- **Known gap:** xactflow cuts `3'h9` to its 3 bits before rtlgen sees it, so it is tied as 1.
- **Revisit if:** xactflow keeps a literal's value whole, or a real input ties with a fill literal.

## D23. Part selects at instance ends
*2026-11-27 · active · supersedes D13 item 4 at instance ends; D9 item 2 and D12 item 3 by bits*

- **Decision:** an ad hoc connection may reach part of an instance port.
  1. Each connection is still one net (D9), as wide as the bits it takes. A port reached in parts
     is written as a concatenation of its pieces from its left bit: `.status({SimpleWire, low})`.
     A port reached whole is written as before.
  2. Opposite bit orders stay refused (D12 item 4), between two ranges too, naming both.
  3. Range: whole numbers of 0 or more, worked out with the design's parameters, inside the
     port's bounds (its instance's parameters) and running the same way as them; one bit is
     accepted; a range that covers the whole port is the whole port. Refused, naming the
     connection, the port and the range: outside the bounds, against them, negative, not whole
     or not worked out, indices (arrays), a `partSelect` with no range, one on a port with no
     vector.
  4. Connections at the same bits of a port are one net (D9 item 2, by bits); at separate bits,
     separate nets joined at the port. Bits that partly overlap, a whole port and part of it
     included, are refused, naming both connections and ranges.
  5. Bits that no connection reaches: an input's are refused; an output's or `inout`'s are filled
     by an unused wire `<instance>_<port>_<left>_<right>`, declared with the nets:
     `wire [3:0] U2_status_3_0;`. Its name may not clash with another.
  6. Ties (D22) on part of a port: a value on bits of an input, sized to them, inside the
     concatenation (`.anotherPort({x, 3'h2})`); refused on bits of an output or `inout`. `open`
     gives the bits an unused wire, an input's too. `default` on part of a port is refused. D22
     item 6 applies by bits.
- **Why:** 7.6.2 a (p.179): `partSelect` "defines the sub-range of the port being referenced";
  C.22.2 (p.310): it selects consecutive bits. Annex I's `SimpleWire` (p.738) joins
  `U1.anotherPort` whole to `U2.status[7:4]`. The standard does not say how an ad hoc
  connection's bits pair up when ranges run opposite ways, nor what overlapping selections mean,
  so both are refused. A concatenation keeps D9's net per connection, and the unused wire shows
  which output bits nothing reads. Verilator lints `.d_o({b, spare})` clean.
- **Considered:**
  1. A net per split port, connected in slices: an invented name.
  2. Pairing left to left, as the bus rule (6.5.5.1 b) does: the standard does not extend it to
     ad hoc connections.
  3. A single index as a bit select: indices are for arrays.
  4. A subset as a slice of the wider net.
  5. Refusing an output's unread bits unless tied `open`.
  6. Taking default bits from the port's default value.
- **Revisit if:** the IEEE 1685 working group says how ad hoc bits pair up, or a real input has
  overlapping selections.

## D24. Part selects at the top-port end
*2026-11-30 · active · supersedes D17 item 2's `partSelect`; D15 and D16 items 3 and 4 by bits*

- **Decision:** an ad hoc connection may reach part of a top port.
  1. A net that reaches a slice of a top port is that slice, with no wire (D15): `.q(gpio_o[3:0])`,
     or `hash_o[1]` for one bit, also inside a concatenation: `.q({gpio_o[7:4], low})`.
  2. Opposite bit orders between a top slice and an instance port are refused (D23 item 2).
  3. Range: D23 item 3's rules. The top port's own bounds are worked out with the containing
     component's parameters (D14).
  4. Connections at the same bits of a top port are one net; at separate bits, separate nets;
     bits that partly overlap are refused. A net that reaches two top slices, of two ports or of
     one, is refused (D15 item 3).
  5. D16 items 3 and 4, bit by bit: bits of a top output that no connection reaches are refused,
     naming them; a slice of a top output that only instance inputs reach is refused; unreached
     bits of a top input or `inout` are accepted.
  6. Ties (D22) on a slice of a top output: a value becomes `assign gpio_o[15:8] = 8'h5a;`;
     `open` leaves those bits undriven on purpose, and they count as reached. A value or
     `default` on a slice of a top input or `inout` is refused, and so is `default` on a slice of
     a top output (SCR 6.23). D22 item 6 applies by bits.
- **Why:** 7.6.2 b (p.179) gives a top port's `partSelect` the same words as an instance port's,
  and says nothing more: not the bit order, overlaps, unreached bits, ties, nor whose parameters
  the range uses. Triglav drives `hash_o[4:0]` bit by bit from four instances; without slices it
  would need a glue component that only concatenates. Verilator lints `.q(gpio_o[3:0])` clean.
- **Considered:**
  1. A wire per connection and an `assign` to the slice: needs a direction, so no `inout`.
     Keeping the refusal: Triglav needs slices.
  3. The range's bounds with the component's parameters: the standard does not grant them.
  4. Accepting overlaps, with direction checks by bit.
  5. Accepting unreached output bits, or driving them with 0.
  6. Ties on whole top ports only: a top output with spare bits could not be tied.
- **Revisit if:** a real input has a pass-through between top slices.

## D25. Defaults for a logical port that one end maps
*2026-11-30 · active · supersedes D19 item 1; extended to top outputs by D30 (2026-11-30); items 1
and 6's sizing of the default superseded by D36 (2026-12-02)*

- **Decision:** a logical port that only one end of an interconnection maps makes no net. Its
  physical port is handled by direction:
  1. An input gets the logical port's default value from the abstraction definition, sized to
     the port and written in the port connection like a tie (D22 items 1 and 2):
     `.m0_pslverr_i(1'b0)`.
  2. An output or `inout` is written open (D21).
  3. An input whose logical port has no default is an open input (D21): an ad hoc connection may
     reach it, a tie for instance; otherwise it is refused.
  4. An input with a default that an ad hoc connection also reaches is refused, naming both.
  5. When the abstraction definition sets `match` on the logical port, it is refused in any
     direction (SCR 6.33).
  6. The default follows D22 item 7's value rules, worked out with the abstraction definition's
     own parameters. An `abstractionRef` that sets their values (`configurableElementValues`)
     is refused.

  `logicalTieOff` stays refused (D20 item 4).
- **Why:** 7.5.5 Rule A (p.177): a pin mapped on one side "will be connected to" the default
  value of its logical port; Table C.2 agrees. It says nothing about a port with no default, nor
  about directions, and a constant on an output would fight it (D22 item 3). Rule B: ad hoc
  connections are made "in addition", so a default and an ad hoc connection would give one pin
  two sources. 5.4.2 and SCR 6.33: with `match`, a port mapped on one side "shall" be mapped on
  the other, and xactflow 0.4.1 does not check it. E.3.7: the default sees only its own
  document's parameters. `logicalTieOff` (6.7.3.2 c, p.74) has one sentence, which says neither
  which side is tied nor how it is sized, and its type contradicts itself (the text says a
  positive integer, the figure a bit vector). No input at hand uses either; Triglav does not.
- **Considered:** `logicalTieOff` as well; neither. A net and an `assign` for the default.
  Refusing an output, or a constant on every direction. Refusing an input with no default, as
  D19 item 1 did: an abstraction definition is often a standard bus file the designer cannot
  edit. Letting the ad hoc connection win. Ignoring `match`. Cutting the default to the width.
  Applying the `abstractionRef`'s values.
- **Revisit if:** a real input uses `logicalTieOff`, or sets abstraction parameters from an
  `abstractionRef`.

## D26. Ranges in bus port maps
*2026-11-30 · active · supersedes D18 item 2's width, D19 items 2 and 5, D20 item 4's
`logicalRange`, `partSelect` and repeated maps; item 3's refusal of the same output bits on two
nets superseded by D33 (2026-12-01)*

- **Decision:** port maps may take part of a logical port, and part of a physical port.
  1. Net: one per logical port both ends map, named as in D18, numbered like the logical port and
     covering every logical bit either end maps: `wire [31:0] apb_mspu_csr_PADDR;`. Each port
     map connects its physical bits to the net's slice of the logical bits it carries, written as
     the whole net, `net[b]` or `net[l:r]`: `.s_apb_paddr_i(apb_mspu_csr_PADDR[5:0])`. A port
     map with no logical range carries `[W-1:0]` for its W physical bits, so two ends of
     different widths are accepted.
  2. Logical bits that only one end maps: an output's or `inout`'s are driven and not read; an
     input's are refused, naming the bits.
  3. A physical port reached in parts, by several port maps or by bus and ad hoc connections, is
     a concatenation from its left bit (D23 item 1):
     `.host_req_i({obi_host3_REQ, obi_host2_REQ, obi_host1_REQ, obi_host0_REQ})`. Unreached bits
     as in D23 item 5. Bus and ad hoc pieces may share a port at separate bits; the same bits on
     both, or on two bus nets, are refused (D19 item 5, by bits).
  4. Ranges sit in the component, so they are worked out with the instance's parameters, as port
     widths are (D12). A `partSelect` follows D23 item 3. A logical range must be whole numbers
     of 0 or more, as many bits as its physical side (SCR 6.18). A bus interface may map a
     logical port several times at separate logical bits (SCR 6.20), and a physical port at
     separate bits; overlaps are refused. Whether a logical range lies inside the abstraction
     definition's width (SCR 6.19) is not checked.
  5. Bit order follows the standard: ascending and descending physical ports are both accepted,
     so D19 item 2's refusal goes for bus nets. A `partSelect` must run like its port, and a
     logical range must run down.

  Two inputs or two outputs on the same logical bits stay refused (D19 item 3, by bits).
- **Why:** 6.5.5.2 (p.68): "Like logical bit numbers from each interface are connected". 6.5.5.1
  b and B.1.7: within a port map, the logical left bit meets the physical left bit, down to the
  right ones, which is how SystemVerilog connects a port, so `net[logical bits]` pairs the bits
  as the standard says. B.1.7 b: with no logical range, `[abs(physical.left - physical.right):0]`.
  6.7.3.2: one physical port may be mapped by several port maps. SCR 6.17 to 6.20 and 6.34 are
  stubs in xactflow 0.4.1. The standard does not say what bits only one end maps connect to;
  14.2 (p.226) treats unconnected address bits as not reachable. SCR 6.19 cannot change the RTL,
  as bits meet by number at both ends: checking it would validate the XML (D19 item 2's reason).
  Triglav uses 169 `partSelect`s and 7 logical ranges: its interconnects pack one bus per slice
  of a wide port, and its APB targets map only the low address bits.
- **Considered:**
  1. A net of only the bits both ends map, with unused wires for the rest.
  2. Default bits for an input: Rule A is stated per port. Refusing an output's extra bits:
     refuses Triglav's 7 narrow targets.
  3. D19 item 5 for whole ports: a spare input slot could not be tied.
  4. Checking SCR 6.19.
  5. Refusing opposite bit orders, as D23 item 2 does: refuses connections the standard defines.
- **Revisit if:** bus and ad hoc nets merge (step 9: Triglav's `instr_addr_top` and `hash4` tap
  bus outputs ad hoc), or a real input uses an ascending logical range.

## D27. Port maps that connect nothing are left out
*2026-11-30 · active · supersedes D20 item 3's `excludePorts` and item 4's `isInformative`*

- **Decision:** at each end of an interconnection, these port maps are left out, and everything
  else runs as if they were not there:
  1. an informative one (`isInformative` true);
  2. every port map of a physical port that the end's `excludePorts` names.

  A logical port they leave out is then mapped by the other end only (D25). Left-out port maps
  are not checked, as they connect nothing. An `excludePort` that no port map of the interface
  uses is refused.
- **Why:** 6.7.3.2 d (p.74): an informative port map is "used only for information purposes. No
  connections will be made to the referenced physical port"; Annex I (p.713) maps a clock this
  way. 7.4.2 (p.175): excluded ports "are treated as if they are not defined in the portMap of
  the referenced interface", and their names "need to exist in a portMap". `excludePorts` names
  physical ports, not logical ones. The standard does not say what either means for the other
  end; leaving the port map out lets D25 answer it.
- **Considered:** `isInformative` only, which has the clearest text; neither.
- **Revisit if:** the IEEE 1685 working group says how an informative or excluded port counts
  for the other end.

## D28. A module name the input does not give is the component's VLNV name
*2026-11-30 · active · supersedes D1 item 3's and D4 item 3's refusal of a missing `moduleName`*

- **Decision:** where the input gives no module name, the module is named after the component's
  VLNV name:
  1. A component instantiation with no `moduleName`: for the top (D1 item 3) and for each
     instance (D4 item 3).
  2. A view of the containing component that instantiates the design (D1 item 1) but has no
     `componentInstantiationRef`: the containing component's VLNV name.

  The name must still be a legal identifier (D5): a VLNV name such as `soc_a.component` is
  refused. A leaf component with no view that has a `componentInstantiationRef` is still refused
  (D4 item 4).
- **Why:** 6.15.3.2 f (p.118): "If the moduleName element is not present, then its value
  defaults to the component VLNV name." D1 and D4 refused against this stated default, which was
  missed on 2026-11-18. For a view with no component instantiation the standard says nothing:
  each reference of a view is optional (6.15.1.2), and an instantiations group needs one or more
  of the three (6.15.2.2), so a component with only a design instantiation is valid. Extending
  the same default keeps the name one the input gives, its VLNV, rather than a guess. Triglav's
  builder (view `structural`) and Kactus2 (Didactic's `hierarchical` views) write hierarchical
  components this way. archidesc always writes a `moduleName`, so it is unaffected.
- **Considered:**
  1. Only the standard's default, still refusing a view with no `componentInstantiationRef`:
     refuses every hierarchical component of Triglav and Kactus2.
  2. Neither: refuses what the standard defines.
  3. The VLNV name with `.component` stripped: fits archidesc naming only (D1 considered 3).
- **Revisit if:** a real input names a hierarchical component's module some other way, or the
  IEEE 1685 working group says how a netlister names a generated module.

## D29. One module per sub-design
*2026-11-30 · active · supersedes D4 item 2; extends D1, D2, D8 and D14 to every level*

- **Decision:** a hierarchical instance is an instance of a module generated from its
  component's design in the same run, written to a file `<module>.sv` of its own. Each
  sub-design is linked against its own component and written by the same rules as the top: its
  ports are its component's (D14), its name follows D1 and D28, and every refusal applies at
  every level. The instance is written with no parameters.
  1. Hierarchical: a component with a view that has a `designInstantiationRef`. A view that also
     has a `componentInstantiationRef`, as archidesc writes, is hierarchical, and its
     `moduleName` names the module. A view with a `designConfigurationInstantiationRef` next to
     its `designInstantiationRef`, as Kactus2 writes, uses the design; the configuration is
     ignored.
  2. Refused, naming the views: a view that reaches its design only through a
     `designConfigurationInstantiationRef`, views that reference different designs, and a
     component with a hierarchical view and also a view naming only an RTL module. Refused too: a
     design that is not in the library or does not link.
  3. Parameters, D8 at every level: refused are `configurableElementValues` on the hierarchical
     instance's `componentRef` or on its component's `designRef`, and a sub-design with
     parameters or whose component instantiation has module parameters. A generated module
     never gets `#( ... )`.
  4. Each hierarchical component gives one module, generated once however often it is
     instantiated, after the top, depth first in design order. Refused, naming both: two
     components that give one module name, and a generated module named like a leaf module
     instantiated anywhere in the hierarchy. A hierarchy that loops back to a component above is
     refused, naming the chain of instances (SCR 1.42).
  5. D2 is checked for every file before any is written, so a refusal writes nothing.
- **Why:** 7.1 (p.168): a component and the design its view references "form a complete
  single-level hierarchical description", and hierarchy nests by putting hierarchical components
  in designs. The standard does not say whether a netlister writes one module per design or
  flattens (6.1: the IP-XACT hierarchy may differ from the RTL's). One module per sub-design
  keeps the hierarchy the input gives, and the parent wires the sub-module's ports as its
  component states them, so the same rules serve every level. Choosing between a hierarchical
  and an RTL view is what a design configuration does (11.5.2), and design configurations are
  left out of step 8. How parameter values on a hierarchical instance or a `designRef` reach the
  sub-design is not stated (7.2.2 e, 6.15.4.2 b). Ignoring them would write wrong RTL with no
  error, and one module per component cannot hold two sets of values without the parameter
  declarations that D8 refuses. Triglav has 2 hierarchical components and Didactic 18, none with
  an RTL view as well; Triglav sets no parameters on them.
- **Considered:**
  1. All modules in the top's file. The top's module only, with the sub-modules expected from
     elsewhere (D4 considered 2): the parent would instantiate a module that nothing writes.
  2. Picking a view when a component has both kinds: a silent guess.
  3. Ignoring parameter values on hierarchical instances: wrong RTL with no error.
  4. Renaming a module that clashes: a silent rename, as D1 considered 5 rejects.
- **Revisit if:** a real input passes parameter values down to a sub-design (with D8), has a
  component with both hierarchical and RTL views, or uses design configurations, which stay
  refused until one does.

## D30. A bus interface of the top is wired straight to the instance
*2026-11-30 · active · supersedes D20 item 2's `hierInterface`; extends D15, D16 and D25 to bus
interfaces of the top; item 3's default sizing superseded by D36 (2026-12-02)*

- **Decision:** an interconnection with a `hierInterface` joins a bus interface of an instance
  with a bus interface of the containing component, the top:
  1. Form: no net. Each piece of an instance port is connected straight to the slice of the top
     port that carries the same logical bits, as D15 and D24 do for ad hoc connections:
     `.s_paddr_i(s_apb_paddr_i)`, or with ranges `.paddr_i(s_apb_paddr_i[5:0])`, numbered as in
     D26.
  2. Which: one instance bus interface and one `hierInterface`, both initiators or both targets.
     Refused, naming the interconnection: any other pair of modes, mirrored and system ones
     included, and broadcast (more than one of either). The top's bus interface is checked as an
     instance's is: one `abstractionType`, and port maps rtlgen can wire (D20 items 3 and 4,
     D26, D27). xactflow's `link()` already reports a `hierInterface` naming no bus interface of
     the top, and a bus interface in two interconnections (SCR 2.3).
  3. Between the two sides, the rules between two instances, with the top port as the other end:
     - bits both sides map: an input with an input, an output with an output, an `inout` with
       either; an instance output on a top input is refused (D16 item 3), and so is an instance
       input on a top output, as nothing drives it;
     - logical ports or bits only the instance maps: D25 and D26 item 2;
     - a logical port only the top maps: a top input or `inout` is left unused (D16 item 4); a
       top output takes the logical port's default value as an `assign` (D25), and is refused
       when there is none; one with `match` is refused;
     - top output bits that only the top maps are refused.
  4. A top port bit reached through a `hierInterface` and also another way, by an ad hoc
     connection, a tie or another interconnection, is refused, naming both.
- **Why:** 7.3.1.2 b (p.172): an interconnection is one active interface with more active
  interfaces and zero or more hierarchical ones, or with one or more hierarchical ones. 7.4: a
  `hierInterface` is "a non-monitor interface connection point on the boundary of the containing
  component". Its mode is the instance's, not the mirror of it: SCR 2.6, "A hierarchical
  interface of type target shall connect only to active interfaces of type target", and SCR
  10.2. Directions are per interface (SCR 6.5, 6.6), so a top target has inputs where its
  instance has inputs, and the port is wired straight through. For the bits the standard states
  only the logical-bit rule (6.5.5.2), so each piece meets the top port slice that carries the
  same logical bits. Annex I (I.7, p.738) shows such interconnections, with no containing
  component. A top output must be driven, for D16's reasons. Triglav's `s_apb` is a target with
  a target, with all 21 logical ports mapped on both sides, same directions and widths.
- **Considered:**
  1. A bus net per logical port as in D18, with an `assign` to the top port: an extra wire, and
     an `assign` whose side depends on the direction.
  2. Accepting mirrored and system modes, or any modes.
  3. Refusing a top output that only the top maps instead of giving it its default; refusing
     every logical port that only one side maps.
  4. Merging a bus and an ad hoc reach on one top port: that is the question Triglav's taps raise,
     left to step 9. Until then a clock mapped in a top bus interface and also fanned out ad hoc
     is refused.
- **Revisit if:** a real input exports a bus interface in a mirrored or system mode, broadcasts
  through the top, or reaches a top port both through a bus interface and ad hoc (step 9:
  Triglav's taps).

## D31. A module parameter's value may be a package name
*2026-12-01 · active · amends D7 item 5; Triglav no longer needs it since D39 (2026-12-02)*

- **Decision:** a module parameter whose value comes to a bare SystemVerilog package name,
  `pkg::NAME`, is written with that name as it stands:
  `.MEM_MAP(apb_rt_subsystem_addr_map_pkg::APB_RT_INTERCONNECT_I_ADDR_PAIRS)`.
  1. Form: only `identifier::identifier`, the whole value. It is reached directly or through
     plain references: while a value is exactly one parameter's `parameterId`, it is followed to
     that parameter's value in this design, the override if there is one, else the default.
     `pkg::W + 1`, `pkg::A[3]` and `{pkg::A, pkg::B}` are still refused, as D7 item 5 refuses any
     value the evaluator cannot work out.
  2. Limits: refused when the module parameter, or a parameter on the way, has a `minimum` or
     `maximum`, which cannot be checked against a name.
  3. Other uses: a parameter whose value is a package name is still refused anywhere a number
     is needed (a port's width, a tie, a default, a port map's range, another module parameter's
     expression), and the message names the package name as the reason.
  4. No package is written and no `import`: the compile flow has to supply the package. If it
     does not, the compiler stops (Verilator: `PKGNODECL`).
- **Why:** `pkg::NAME` is not an IP-XACT expression: only parameter identifiers may be named
  (E.6.3.4, E.6.4, pp.337-338), and SCR 5.1 (p.245) says expressions "shall reference only
  parameters in the document using their parameterId". The input breaks SCR 5.1 knowingly:
  IP-XACT has no user-defined types or constants (E.2, E.8), so a value such as Triglav's
  `addr_map_rule_t` array cannot be written in IP-XACT at all, only named. The standard says
  nothing on what a tool does with a name it cannot work out, so refusing and passing it on are
  both the tool's choice. Passing it on only as the whole value keeps rtlgen out of rewriting
  SystemVerilog text, and a misspelt name still stops the compiler, not the simulation. Triglav
  needs it twice: `SOCGEN_XBAR_ADDR_RULES` on the OBI interconnect and `MEM_MAP` on the APB-RT
  interconnect, each the module parameter's own id with the package name as the design's
  override. Neither has limits or another use.
- **Considered:**
  1. Refusing, as D7 does: Triglav could never be exported, as its address rules cannot be an
     IP-XACT value.
  2. Passing on any value the evaluator cannot work out: a typo would go into the RTL unseen.
  3. Package names inside expressions (`pkg::W + 1`): rtlgen would rewrite SystemVerilog text.
  4. Skipping the limits silently.
- **Revisit if:** rtlgen writes the address-map packages itself (step 10), XactFlow's evaluator
  learns package names, or a real input needs a package name inside an expression. Also when
  XactFlow implements SCR 5.1 or 5.18: both are single-document rules, so it will then report
  such a design as an error, in the library and in `link()`, and refuse it before rtlgen runs.

## D32. Structured ports of a packed struct type
*2026-12-01 · active · amends D13 item 2, D17 items 1 and 2, and D21 item 3, for packed structs;
item 1's refusal of `vectors` and item 3's limit superseded by D41 (2026-12-02); item 1's refusal
of unpacked structs and `subPorts` superseded, and item 4 limited to packed structs, by D43
(2026-12-02)*

- **Decision:** a structured port of a SystemVerilog packed struct type is declared with that
  type and connected whole.
  1. Which: a packed `struct` with a direction of `in` or `out`, no `subPorts`, no `vectors`, and
     one `structPortTypeDef` with no `typeParameters` and a `typeName` of the form `[pkg::]name`
     followed by zero or more `[number:number]`. Refused, naming the port: sub-ports, a union or
     an interface, an unpacked struct, `inout`, `vectors`, a phantom port, several type
     definitions, type parameters, and a `typeName` of another form.
  2. Declaration: the `typeName` as it stands, with no `wire`:
     `output pad_attr_pkg::slvs_driver_t[4:0] hash_pad_attr_o,`.
  3. Connections: only an ad hoc connection joining one instance port and one top port, both
     structured, whole, in the same direction (an output with an output, an input with an
     input). The instance port is connected to the top port, as D15 does: `.x(x)`. Refused,
     naming the connection: a `tiedValue`, a `partSelect` or `subPortReference`, a port map that
     names a structured port, a wire port in the connection, more ports than these two, a
     structured net between two instances, a port in two connections, and a top output that
     nothing drives.
  4. Types: two structured ports join when the type part (`[pkg::]name`) is the same text and,
     after one-element dimensions (`[0:0]`) are dropped, the dimensions have the same sizes in
     the same bit order: `gpio_t[0:0]` joins `gpio_t`, and `gpio_t[7:0]` joins `gpio_t[8:1]`.
     Refused: `gpio_t[7:0]` with `gpio_t[0:7]`, `gpio_t` with `slvs_driver_t`, and `gpio_t` with
     `pad_attr_pkg::gpio_t`.
  5. An instance's structured output that nothing reaches is left open, `.seu_events_o()` (D21).
     A structured input that nothing reaches is refused.
- **Why:** a structured port is one whose bits are grouped as a struct, union or interface
  (6.15.23.2, p.147). `subPorts` is optional in the schema, and the `typeName` is a free string
  (6.15.25.2, p.150), so a port with no sub-ports that names its SystemVerilog type is valid,
  though the standard does not say what it means. Packed structured ports "can be connected to
  other packed structured ports with the same or different typeName ... or to vectored wire
  ports of the same bit width" (6.15.23.2 a), and SCR 6.24 asks ad hoc connections for the same
  number of bits. rtlgen cannot work out a type's width, as only the package knows it, so it
  joins only what is the same type by its text. This is stricter than the standard but never
  joins two widths. Declaring the port with its type and no `wire` makes it a variable, which
  works for 2-state member types where `wire T` is illegal, and a second driver is still a
  compile error. Triglav has 28 structured ports, all packed structs with direction `out`, no
  sub-ports and no vectors, and 18 ad hoc connections to them, each one instance port to the top
  port of the same name. 7 of those join `gpio_t[0:0]` to `gpio_t`, which item 4 accepts.
- **Considered:**
  1. Also `vectors` on structured ports, and unions.
  2. Typed nets between two instances, which need a declaration that Triglav does not use.
  3. Declaring `output wire T`: illegal for 2-state member types.
  4. Leaving the type check to the compiler, which warns about different widths in a packed
     connection but does not stop. Comparing `typeName` text exactly: refuses 7 of Triglav's 18
     joins.
- **Revisit if:** a real input has structured ports with sub-ports, vectors, unions, interfaces
  or unpacked structs, a structured net between instances, or fan-out from a structured top
  port; or XactFlow implements SCR 6.50 (structured port compatibility, XactFlow issue 19),
  which would check what item 4 checks.

## D33. An output on several nets drives the others with assigns
*2026-12-01 · active · supersedes D26 item 3's refusal of the same bits on two nets, for outputs*

- **Decision:** an instance output whose bits are on several bus nets, or on a bus net and in an
  ad hoc connection, stays connected to one net, and each other net is driven from it by an
  `assign`.
  1. Several bus nets: every interconnection keeps its own net (D18). The output is connected to
     the first net it is on, in design order, and each other net is driven from that one:
     `assign apb_rt_gpio_PADDR = apb_rt_mspu_csr_PADDR;`. Only the same output bits that are the
     whole of every bus net they are on: refused, naming the port and the nets, are a shared
     piece that is only part of a net, and pieces of one port that partly overlap across nets.
  2. A bus net and an ad hoc connection: the output stays on its bus net, which must be the
     whole of that net, and the ad hoc net, or the top port or slice it reaches, is driven with
     the bits of the bus net that its connection takes: `assign hash_o[4] = obi_device4_ERR;`,
     `assign instr_addr_top = obi_host1_ADDR[31:28];`. The ad hoc side may take the whole port
     or a slice. Refused, naming both: another output or `inout` on that ad hoc net (SCR 6.9).
  3. An input or `inout` on several nets is still refused (D26 item 3): an input on
     two nets would have two drivers (SCR 6.9).
  4. The assigns come after those of tied top outputs (D22) and of top-port defaults (D30).
- **Why:** "The same physical port may be mapped to a number of different logical ports on the
  same or different bus interfaces" (6.7.3.2, p.172), and "The same ports that make up a
  busInterface can be used in ad hoc connections" (7.5, p.176). An output on several nets is one
  driver of its port connection equivalence class (B.1.6, p.232), so it meets SCR 6.9. The
  standard does not say how a netlister writes it: one net or several. Keeping each
  interconnection's own net keeps D18's names, and an `assign` from the first net is how socgen
  and the old exporter write it. Triglav needs both: the APB-RT interconnect's 11 shared outputs
  (`m_paddr_o`, `m_pwdata_o` and the A/B/C copies of `m_pstrb_o`, `m_pwrite_o`, `m_penable_o`) are
  each the whole of a net in all 7 APB interconnections (66 assigns), and two outputs are tapped
  ad hoc: Ibex's `instr_addr_o` and the OBI-to-APB bridge's `obi_err_o`.
- **Considered:**
  1. One net for the shared output, named after the first interconnection or after the driving
     port: changes D18's names for the other interconnections.
  2. Slices: `assign net2[a:b] = net1[c:d]` for an output that is part of a net. Triglav has
     none.
  3. Taps as a step of their own (9d): the same pattern, so they went in with this one.
- **Revisit if:** a real input shares only part of a bus net, shares an input or `inout`, or
  XactFlow implements SCR 6.9, which would check item 2's second driver.

## D34. Errors in the library are refused
*2026-12-02 · active*

- **Decision:** rtlgen refuses to export when the library reports an error, anywhere in it,
  naming each error and where it is: "the library has errors: duplicate VLNV ... (...)". The
  check comes before linking, after the checks of the export's own input (options, one design,
  no design configuration). Warnings are ignored.
- **Why:** XactFlow records what it finds while reading the library in `library.diagnostics`:
  VLNVs used twice (SCR 1.1), the single-document SCR checks of every document, and, as
  warnings, the files it skips. The errors on components are reported nowhere else, as `link()`
  checks only the design's own document. `xactflow rtlgen` already refuses to call any exporter
  when the library or the link reports an error, anywhere in the library. A program that calls
  `RtlExporter().export()` itself skips that check; refusing the same errors keeps the two ways
  the same. rtlgen only reads what XactFlow found and checks nothing itself, so it repeats none
  of XactFlow's checks.
- **Considered:**
  1. Only the errors of the documents the design uses: looser than the CLI, and matching an
     error to its document means reading its `location` text, which has several forms.
  2. Leaving it to the caller, as the CLI does: a Python caller would get no protection.
- **Revisit if:** XactFlow's `Exporter` contract says the library it passes has no errors, or
  XactFlow gives each diagnostic its document.

## D35. Checks that an SCR covers belong to XactFlow
*2026-12-01 · active*

- **Decision:** rtlgen does not repeat checks that XactFlow makes. A check whose condition an
  Annex B semantic consistency rule (SCR) forbids, so that valid input never reaches it, belongs
  to XactFlow:
  1. Until XactFlow implements that SCR, rtlgen keeps its check, and the message names the SCR.
     The checks are listed in `docs/scr-checks.md`.
  2. At each XactFlow release, the SCRs it newly implements are compared with that list. A check
     is removed once XactFlow's check reaches the same documents and the same parameter values
     as rtlgen's.
  3. What stays in rtlgen: refusals of valid input it cannot write yet, including those that also
     catch input an SCR forbids, and its own decisions beyond the standard, such as names (D5)
     and overwriting (D2). XactFlow's findings are read, not repeated: the errors of `link()`
     and of the library (D34).
- **Why:** XactFlow is the checker that every exporter shares. A check written twice drifts, and
  costs code to write and keep. Removing them all now would let input the standard forbids
  through to wrong RTL with no error: XactFlow 0.5.0 implements 15 of the 281 SCRs (1.2, 1.5,
  1.9, 2.1 to 2.10, 2.17 and 13.5), and none of the 59 port rules (6.x). An SCR that XactFlow
  implements may still cover fewer documents than rtlgen needs: 0.5.0's SCR 1.2 checks only the
  instances' components, not the component that holds the design.
- **Considered:**
  1. Removing every check an SCR covers now: wrong RTL with no error until XactFlow catches up.
  2. Keeping them for good: checks in two places that drift apart.
  3. The list inside this entry: it changes with every XactFlow release, and entries here are
     superseded, not edited.
- **Revisit if:** XactFlow implements SCRs (at each release), or it states that exporters get only
  input that passed every SCR it implements.

## D36. A port map takes its own logical bits of a default
*2026-12-02 · active · supersedes D25 items 1 and 6's sizing of the default to the port, and the
same for top outputs in D30 item 3*

- **Decision:** a physical port that takes a logical port's default value, an instance input
  (D25) or a top output (D30), takes the logical bits that its port map carries of the default.
  Bit i of the default is logical bit i: a port map of logical bits `[15:8]`, with a default of
  `32'h1234AB01`, gets `8'hab`.
  1. The default is a whole number of 0 or more (D22 item 7). It must fit the logical port's
     width for the interface's mode (`onInitiator` or `onTarget`), worked out with the
     abstraction definition's parameters, when the definition gives a width. With no width, any
     size is accepted, and each port map takes its bits.
  2. A width that cannot be worked out, or is not a whole number of 1 or more, is refused.
- **Why:** Rule A (7.5.5, p.177) connects the pin to "that default value", the default of the
  whole logical port: "the default logic value for this wire port" (5.5.2 e.1). Logical bits are
  numbered from 0, with bit 0 the least significant (5.7.2 b, 6.5.5), and a logical range names
  those bits (B.1.7), so a port map of `[15:8]` carries bits 15 to 8 of the port. The standard
  does not say that bit i of the default is logical bit i. That is an inference, the natural
  reading of a bit vector, and is recorded as one. With no width, the logical port has no upper
  bound (6.5.5), so no default is too big for it. Before this, D25 sized the default to the
  port. That was right while logical ranges were refused, but from step 7g (D26) rtlgen wrote the
  default's low bits whatever bits the map carried, which is wrong RTL with no error. It also
  refused a valid default whose upper bits belong to other logical bits. Triglav has no such
  case.
- **Considered:**
  1. Refusing a default on a port map whose logical range does not start at 0: no inference, but
     it refuses what the reading above settles well enough.
  2. Bounding the default by the highest bit the map carries: refuses valid defaults whose upper
     bits belong to other port maps.
  3. Keeping D25's bound to the port when no width is given. Dropped: a whole-port map with no
     width now takes the low bits of a default that is too big for the port, by the same rule.
- **Revisit if:** the IEEE 1685 working group says how a default's bits map to logical bits, or an
  input sets the abstraction definition's parameters from an `abstractionRef` (refused, D25
  item 6).

## D37. A worked-out value wider than 32 bits is sized hex
*2026-12-02 · active · amends D7 item 2 for values wider than 32 bits*

- **Decision:** a module parameter's worked-out value (D7 item 2) that is a whole number wider than
  32 bits is written as sized hex at its own bit length: `.MEM_MAP(390'h2c0001…)`. A value that
  fits 32 bits stays a plain decimal, as before, so no output that existed changes. A negative
  value that wide is refused.
- **Why:** a plain decimal is a 32-bit number in SystemVerilog (IEEE 1800-2017 5.7.1), and
  Verilator stops on a wider one: "Too many digits for 32 bit number". Decoder tables that
  components write as expressions (D39) are 448 to 576 bits. XactFlow's `evaluate()` returns a
  number with no width (D7), so the value's own bit length is the width rtlgen knows; SystemVerilog
  zero-extends it to the parameter's declared width, so the value is exact. A negative value would
  need a signed literal whose meaning depends on the parameter's type, which rtlgen does not know.
- **Considered:**
  1. Every worked-out value as sized hex: changes all existing output (`9600` would become
     `14'h2580`) against D7's choice of plain decimals.
  2. The module parameter's declared width: needs a width from the IP-XACT (`dataType`, vectors),
     which is not always given or reliable.
- **Revisit if:** XactFlow's evaluator gives a value's width. Writing at the expression's width
  would also silence Verilator's `WIDTHEXPAND` warning, which a value shorter than its parameter
  gets: on Triglav, `MEM_MAP` (390 bits into 448) and the crossbar's table (400 into 576; socgen's
  480 bits got the same warning).

## D38. Address windows come from transparent bridges
*2026-12-02 · active*

- **Decision:** a decoder is an instance whose component has a target interface with
  `transparentBridge` elements. Its windows are the initiator interfaces those bridges reference,
  in the component's bus interface order: each one's `baseAddress` is the window's base, and the
  `range` of the address space its `addressSpaceRef` names is its size, worked out with the
  instance's parameter values, the design's overrides in place (D6).
  1. Only what Triglav's description needs is read. Refused, naming the instance and the
     interface: an opaque bridge (a `subspaceMap` in a memory map of the component), a bridge to an
     interface that is not an initiator (SCR 3.6), an initiator with no `addressSpaceRef` or no
     `baseAddress`, an `addressSpaceRef` naming no address space of the component,
     `addressUnitBits` other than 8 (absent means 8), and a base or range that cannot be worked
     out, is not a whole number, or is negative (the base) or 0 (the range).
  2. The `addressMapping` vendor extension that XactFlow-archidesc writes on interconnections is
     not read.
  3. Windows are not checked against each other: two that overlap are written as they are.
- **Why:** IEEE 1685-2022 places addresses inside components only. An interconnection holds no
  address (7.3.1.2 lists what it holds), and a component that routes addresses is a bridge (6.6.2).
  A transparent bridge is one where "all addressing entering the target interface exits the above
  referenced initiator interface without any modifications" (6.7.6.2), which is what Triglav's two
  interconnects do: the OBI crossbar passes the full address on (`device_addr_o = slave_req.addr`)
  and the APB-RT interconnect too (`m_paddr_o = s_paddr_i`); each only picks the port. The
  initiator's `addressSpaceRef` and `baseAddress` place its address space (6.7.5.2, 13.5 equation
  34), and an address space's `range` is mandatory (6.11.1.2). The archidesc extension is, in its
  author's words, "a placeholder, not a standards-compliant addressing mechanism", to be replaced:
  reading it would build on what is meant to go. The SCRs on addressing (Tables B.8, B.9, B.11)
  are all unimplemented in XactFlow 0.5.0, and no SCR asks a decoder's windows not to overlap, so
  an overlap check would validate the address map, which is not rtlgen's part (D19 item 2, D35).
- **Considered:**
  1. The archidesc extension, alone or as a fallback: not standard, and meant to be replaced.
  2. Opaque bridges (`subspaceMap`): the form for bridges that remap addresses, which Triglav's do
     not; and both forms, with nothing that needs the second.
  3. Checking that windows do not overlap; converting `addressUnitBits` other than 8 to bytes.
- **Revisit if:** a real input describes a decoder as an opaque bridge or with segments, uses
  `addressUnitBits` other than 8, or XactFlow implements the addressing SCRs.

## D39. A decoder's table is its component's own expression
*2026-12-02 · active · Triglav no longer needs D31*

- **Decision:** rtlgen writes no decoder table into a module parameter itself. A decoder's
  component states its table as the value of its own module parameter, an expression of component
  parameters that its bridge description uses too: one base and one size for each window, which the
  design sets for each instance. rtlgen works it out like any other value (D7, D37). On Triglav:
  `SOCGEN_XBAR_ADDR_RULES = {32'd0, DEVICE0_BASE, DEVICE0_BASE + DEVICE0_SIZE, …}` and
  `MEM_MAP = {M0_BASE, M0_BASE + M0_SIZE, …}`, with `DEVICE0_BASE` the `baseAddress` of `device0`
  and `DEVICE0_SIZE` the `range` of its address space.
- **Why:** each interconnect takes its table in a form of its own: Triglav's OBI crossbar an array
  of `{idx, start, end}` structs, its APB-RT interconnect packed `{start, end}` pairs. Only the
  component knows its module's form, so the component says it, and rtlgen stays the same for every
  IP. Both the table and the bridge read the same parameters, so they cannot disagree. A package
  name (D31) would do it too, but is not an IP-XACT expression: once XactFlow implements SCR 5.1
  or 5.18 it refuses such a design. XactFlow's evaluator works out concatenations of sized values
  (it refuses unsized ones, as SystemVerilog does), and on Triglav the crossbar's table is then
  socgen's value exactly.
- **Considered:**
  1. The design naming a constant of the package rtlgen writes (D31): stops working with SCR 5.1.
  2. rtlgen filling the parameter from the bridges: it would have to know each IP's parameter
     name and form, as socgen knows its own interconnects.
- **Revisit if:** an IP needs a table that an expression of its parameters cannot state.

## D40. A module with decoders gets an address-map package
*2026-12-02 · active · extends D2 to the package files*

- **Decision:** each generated module whose design has decoders (D38) also gets
  `<module>_addr_map_pkg.sv`, written in the same run, after the modules:
  1. For each decoder in design order, a comment naming it and its component, then for each of its
     windows `<INSTANCE>_<INTERFACE>_BASE`, `_SIZE` and `_END`, END being BASE + SIZE, the first
     address after the window, as socgen's END is. Each is a `localparam longint unsigned` in 64-bit
     hex: `localparam longint unsigned OBI_INTERCONNECT_I_DEVICE1_BASE = 64'h10000000;`.
  2. The windows are each decoder's own, as its bridge states them, not added up along the path to
     an initiator: in Triglav's package for `apb_rt_subsystem` the UART is at `64'h40000`.
  3. No index: a window's place in its decoder's table is the component's (D39).
  4. A module with no decoder gets no package, and no module imports one.
  5. Refused, naming the window: a name that is not a simple identifier (D5), two windows that give
     one name (also after upper-casing), an END that does not fit 64 bits, and a package named like
     a generated or leaf module. D2 is checked for the package files with the modules', before
     anything is written.
- **Why:** the package is what a testbench, software or a person reads the windows from, as
  Triglav's testbench reads two window sizes from socgen's `soc_addr_map_pkg`. Names from the
  decoder's own instance and interface always exist and do not change when the wiring does. 64
  bits holds any IP-XACT address (`baseAddress` and `range` are long-integer expressions), and an
  unsigned constant works as an array size, as Triglav's testbench uses it. Adding bases up along
  the path to each initiator (13.5) is the system view socgen gives, but it means following address
  paths across modules and initiators: a feature of its own, not needed by Triglav's testbench.
- **Considered:**
  1. socgen's names (`MEM0_OBI_INTC_SIZE`): they come from Triglav's RDL, not from the IP-XACT,
     so rtlgen would need a naming option for one SoC. Triglav's testbench changes to the new
     names instead.
  2. No package, with Triglav defining its two sizes itself.
  3. Names after the target a window reaches: they depend on the wiring, and a window that reaches
     a top interface or nothing needs other rules.
  4. `_LAST` (BASE + SIZE − 1) instead of `_END`; 32-bit constants, refusing addresses past 4 GB.
  5. Absolute addresses for each initiator, in one package per run.
- **Revisit if:** a real input needs the system view (addresses as an initiator sees them), an
  index, or another naming scheme.

## D41. Structured nets between instances, and packed dimensions in vectors
*2026-12-02 · active · supersedes D32 item 1's refusal of `vectors` and item 3's limit to one
instance port and one top port; item 4's refusal of two drivers left to XactFlow by D42
(2026-12-02)*

- **Decision:** structured ports, as D32 accepts them, may also be joined between instances, and
  may give their packed dimensions in `vectors`.
  1. Dimensions: a structured port's packed dimensions may be in its `typeName`, as before, or in
     its `vectors`, as XactFlow-sv writes them, worked out with the parameter values of the
     instance or of the component that holds the design, like a wire port's range (D12). Then the
     type and the dimensions are written: `obi_pkg::obi_req_t [3:0]`. Dimensions in both places
     are refused, as their order would be a guess. A port's shape is its type and its dimensions,
     wherever they are written, and D32 item 4's rule compares shapes.
  2. Nets: connections that share a structured port are one net, as D9 item 2 has it for wire
     ports, named after the first of them in design order.
  3. Directions: a net has exactly one driver, an instance output or a top input, and any number
     of readers, instance inputs or a top output. A net that reaches a top port is that port
     (D15); any other is declared with its driver's type and no `wire` (D32 item 2's reason):
     `obi_pkg::obi_req_t core_to_xbar_req;`.
  4. Refused, naming the connection: two top ports on one net; no driver, or more than one (SCR
     6.9); ports of different shapes; a net name that is not an identifier or is a top port's, an
     instance's or a bus net's. Ties, part selects, sub-ports, wire ports in the connection, port
     arrays and `inout` stay refused (D32).
- **Why:** Maxime asked for it (in person, 2026-12-02), and designs made with XactFlow's own
  importers need it: XactFlow-sv puts a struct port's packed dimensions in `vectors`, and
  XactFlow-archidesc joins struct ports between any two instances, one ad hoc connection per pair,
  so a fan-out is several connections sharing the output. In IEEE 1685-2022 a connection between
  instances is an ordinary ad hoc connection: packed structured ports may be joined (6.15.23.2 a,
  SCR 6.50) and must carry the same number of bits (SCR 6.24); the standard says nothing on how
  the net is declared in SystemVerilog. XactFlow 0.5.1 checks SCR 6.50 and 6.24, but 6.24 leaves
  out structured ports with no sub-ports, as it cannot count their bits, so rtlgen keeps D32 item
  4's rule of the same type and dimensions. One driver is SCR 6.9's "one out port" per
  connection, and a net with no driver would float. A variable declared with a struct type, with
  one port driving it and several reading it, is legal SystemVerilog: Verilator and slang accept
  it, also for a struct with 2-state members, where `wire` would not be. The net takes its
  driver's type text, as the bits are the same whichever port's text is used and the driver
  defines the value.
- **Considered:**
  1. One output and one input only: refuses archidesc's fan-out.
  2. Any number of outputs, left to XactFlow's SCR 6.9 or to the compiler: a net with two drivers
     would no longer be refused by name.
  3. The `typeName` form only: refuses every design that XactFlow-sv imports with a packed array of
     structs on a port.
  4. Fan-out only as one connection listing all its ports: refuses archidesc's pairwise
     connections for structured ports, but not for wire ports.
- **Revisit if:** XactFlow learns to count a structured port's bits (from sub-ports or type
  definitions), so that D32 item 4's rule could become SCR 6.24's; XactFlow's SCR 6.9 covers
  structured nets, so that the two-driver check goes (D35); or a real input needs `inout`
  structured ports, ties, part selects, or a net between two top ports.

## D42. XactFlow 0.5.1 takes over three checks
*2026-12-02 · active · applies D35 to XactFlow 0.5.1; changes D12 (widths on ad hoc nets) and D41
item 4 (two drivers); rtlgen requires XactFlow 0.5.1 or later*

- **Decision:** rtlgen requires `xactflow>=0.5.1` and no longer checks what that release's SCRs
  check:
  1. an ad hoc net that joins ports of different widths (SCR 6.24);
  2. a port map naming a logical port that the abstraction definition does not define (SCR 6.1).
     A logical port that the definition defines as transactional is still refused by rtlgen, as
     SCR 6.13 is not implemented yet;
  3. a structured net with more than one driver, an instance output on a top input included (SCR
     6.9).

  Such a design is refused by XactFlow's `link()`, which rtlgen runs first (D34 for the library,
  and the link's errors at every level), with XactFlow's message.
- **Why:** D35. XactFlow 0.5.1 implements SCR 6.1 to 6.9, 6.12, 6.19, 6.22, 6.24, 6.50 and 6.57
  to 6.59. Each of the three was checked as `docs/scr-checks.md` asks: XactFlow's check reaches
  the same documents (the instances' components and the component that holds the design, and
  every level, as rtlgen links each sub-design through XactFlow) and the same values (SCR 6.24
  works out widths with the design's parameter values for each instance, and with the
  component's own for the top). SCR 6.9's equivalence classes follow whole port references, and
  rtlgen joins structured ports only whole. The tests that refused these inputs now assert that
  XactFlow reports them. With an older XactFlow these inputs would pass silently, hence the
  requirement.
- **What stays rtlgen's:** D32 item 4's rule of the same type and dimensions, as SCR 6.24 cannot
  count the bits of a structured port with no sub-ports and SCR 6.50 joins packed structs of any
  type; the direction checks on wire and bus nets, which also refuse valid input or follow part
  selects that SCR 6.9's classes leave out; the bit-order check (D12).
- **Considered:** keeping the three checks as well: checks in two places that drift (D35).
  Dropping them without raising the requirement: wrong RTL with no error on XactFlow 0.5.0.
- **Revisit if:** the next XactFlow release implements more of the SCRs in `docs/scr-checks.md`.

## D43. Unpacked structs, and structured ports that list their subPorts
*2026-12-02 · active · supersedes D32 item 1's refusal of unpacked structs and `subPorts`; limits
D32 item 4 to packed structs*

- **Decision:**
  1. An unpacked `struct` is written as a packed one (D32, D41): declared with its type and no
     `wire`, connected whole, to a top port or through a net of its type, with one driver. Its
     `typeName` is the type alone, `[pkg::]name`: dimensions in it are refused, as only a packed
     struct has packed dimensions. Whether two unpacked ports may join, and that an unpacked
     port never joins a packed one, is left to XactFlow (SCR 6.50 c and d), so rtlgen compares
     only the packed ports of a net (D32 item 4). `vectors` on an unpacked struct are SCR 6.58's,
     also XactFlow's.
  2. A structured port that lists its `subPorts`, its fields, is accepted, packed or unpacked,
     and written by its type as without them: the `subPorts` are not read. A connection to one
     field (`subPortReference`) is still refused, and so are unions and interfaces.
- **Why:** XactFlow-sv 0.4.1 (2026-12-02) writes these. A struct typedef it can resolve becomes
  a packed or unpacked struct, as declared, with its fields as `subPorts`; one it cannot resolve
  becomes an unpacked struct with only its `typeName`. rtlgen refused both, so designs imported
  with it stopped. "Unpacked structure ports can only be connected to other structured ports
  with the same typeName" (6.15.23.2 a, p.147), and `subPorts` is optional (6.15.23.2 d,
  p.148). SCR 6.50 d asks for the same `typeName`, `typeDefinition` and `typeParameters`, and
  XactFlow 0.5.1 checks it on every pair of ports in an ad hoc connection; since the same type
  is transitive, that also covers the nets rtlgen makes from connections that share a port.
  Checking it again in rtlgen is what D35 rules out. An unpacked struct port and a net of its
  type are written in the same form as packed ones: `output pkg::t x`, `pkg::t net;`. Verilator
  (`-Wall`) and slang accept this generated RTL, with one driver, two readers and a 2-state
  member. The `subPorts` are not needed, as the type, from its package, already gives the
  fields. Triglav is unchanged: its structured ports are packed and have no `subPorts`.
- **Considered:**
  1. Only unpacked ports joined to a top port, as step 9b began: Maxime's designs also join
     them between instances.
  2. rtlgen comparing unpacked `typeName`s as well: repeats SCR 6.50 (D35).
  3. Checking the `subPorts`, for example that both ends list the same fields: repeats SCR 6.50
     for unpacked structs and SCR 6.24's widths for packed ones (D35).
  4. Keep refusing `subPorts`: designs would then work only with their types left unresolved,
     against what XactFlow-sv asks for.
- **Revisit if:** a design needs a connection to one field (`subPortReference`), a union or an
  interface, or XactFlow drops SCR 6.50.

## D44. The command is `rtlgen`, after the package
*2026-12-07 · active*

- **Decision:** rtlgen is registered with XactFlow as `rtlgen`, so it runs as `xactflow rtlgen`
  and `--then rtlgen`, and `RtlExporter.name` is `rtlgen` too. Up to 0.2.0 both were `rtl`, and
  `xactflow rtl` no longer works.
- **Why:** XactFlow names a plugin's command after its entry point, not after its `name`, and
  every other plugin of the toolchain takes its package's name without `xactflow-`:
  `xactflow-sv` is `sv`, `xactflow-archidesc` is `archidesc`, `xactflow-component` is
  `component` and `xactflow-design` is `design`. `rtl` was never decided: it came with the first
  skeleton.
- **Considered:**
  1. Keeping `rtl`: shorter, but the only plugin not named after its package, and a name any RTL
     exporter could claim.
- **Revisit if:** XactFlow sets its own rule for plugin names.
