# rtlgen

A [XactFlow](https://github.com/IP-XACT/XactFlow) exporter plugin that generates a
SystemVerilog top-level module from an IEEE 1685-2022 (IP-XACT) design.

It is being written step by step. Steps 1 to 7 are done: the plugin is registered with
XactFlow as the `rtl` subcommand, links the design against its library, names the module from
the component that holds the design, and writes the module with that component's ports and
one instance per subcomponent, each named after the module its component gives, with its
module parameters and their values in this design. Instances are wired to each other and to
the top ports through the design's ad hoc connections: one `wire` per net between instances,
and a net that reaches a top port, or a slice of one, is that port or slice. Bus
interconnections between two instances are wired too: one `wire` per logical port that both
ends map, named `<interconnection>_<logical port>` and numbered like the logical port. Ports
may be connected in parts (written as concatenations), tied to constants (`tiedValue`) or left
open; an input that only one end of a bus maps takes the abstraction definition's default
value. Hierarchy and design configurations come in the next step.

## Use

```bash
pip install -e .
xactflow rtl <design.xml> --lib <dir> [--lib <dir> ...] --output <dir>
```

It writes `<module>.sv` into the output folder. It can also take a design straight from an
importer, with no XML file in between:

```bash
xactflow archidesc design.py --lib <dir> [--lib <dir> ...] --then rtl --output <dir>
```

Since XactFlow 0.5.0 this also writes the importer's IP-XACT XML into the same folder; add
`--no-xml` to get `<module>.sv` only.

rtlgen refuses, with a message, anything it does not handle yet (see `docs/decisions.md`):

- options, design configurations, a design that does not link, a module name it cannot find;
- a hierarchical or virtual subcomponent, one in a language other than SystemVerilog, an
  override naming no parameter of the component, a module parameter that is not typed or
  whose value cannot be worked out, parameters on the top itself;
- a top port it cannot declare: a non-wire or array port, one with several vectors, or one
  named like an instance;
- an instance port it cannot leave open: an input that nothing reaches, or bits of one, and a
  bus interface with `connectionRequired` that no interconnection uses;
- an ad hoc connection it cannot wire yet: whole ports of different widths, opposite bit
  orders, a phantom, array or non-wire port, a sub-port, a part select it cannot take (indices,
  outside the port, against it, partly overlapping another), a net that joins two top ports or
  slices, an instance output driving a top input, a top output or bits of one that nothing
  drives, or a connection name that clashes with an instance or a top port or is used twice;
- a tie-off it cannot write: a value on an instance output or `inout` or on a top input or
  `inout`, `default` on a port with no default value or on part of a port, a value that does
  not fit the port or cannot be worked out, or a tied port in another connection;
- a bus interconnection it cannot wire yet: a monitor interconnection, a top bus interface
  (`hierInterface`), more than two ends, modes other than an initiator with a target, no or
  several abstraction types, an excluded port no port map uses, a port map that is tied off
  (`logicalTieOff`), inverted or to a sub-port, an ascending logical range, ranges of unequal
  size, logical or physical bits mapped twice, a physical port that is missing, phantom, an
  array or not a wire, input bits that only one end maps, a logical port with `match` that only
  one end maps, a default it cannot write, two inputs or two outputs on the same bits, a net
  name that clashes, an interconnection name used twice, or a port bit on both a bus net and an
  ad hoc connection.

## Docs

- `docs/decisions.md`: the decisions that shape the exporter, why they were made, and what
  would reopen them.

## Tests

The tests read the XactFlow author's example design, `soc_a`, from the clone that
`RTLGEN_EXAMPLE` names, and skip when it is not set or the generated files are missing (D3).
The example has no licence file, so nothing from it, nor generated from it, goes into this
repository: the generated files live in `build/`, which git ignores.

```bash
pip install -e . pytest xactflow-archidesc==0.4.0
git clone https://github.com/mtravaillard/example_XactFlow.git ../example_XactFlow
export RTLGEN_EXAMPLE=$(realpath ../example_XactFlow)

# The design and the component holding it, into build/soc_a. Rerun when the example changes.
OUT=$PWD/build/soc_a
cd "$RTLGEN_EXAMPLE/xml_to_design"
xactflow archidesc design.py --output "$OUT"
cd -

pytest -q
```

archidesc 0.4.0 needs XactFlow 0.5.0, and brings the `component` and `design` exporters that
write the two files. Before 0.3.1, archidesc wrote a component that D1 refuses.

## Licence

LGPL-3.0-only, see `LICENSE`.
