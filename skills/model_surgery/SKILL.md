---
name: sima-model-surgery
description: Find and rewrite layers the SiMa MLA (Modalix) cannot run, whether an unsupported operator (such as ReduceMin) or an attribute outside MLA limits, such as ConvTranspose or ConvTranspose1d strides other than 1, 2, 4, 8 or 16, pad or resize modes, Pow exponents or Gelu modes, with equivalent rewrites and an equivalence check, or adapt outputs for SiMa BoxDecode. Audits ONNX operator types against the supported-operator database after freezing dynamic dimensions. Use when the user wants dynamic or symbolic ONNX input shapes converted to fixed shapes for the MLA, asks which operators the MLA cannot run, hits an unsupported-operator or attribute error, or wants a compatibility rewrite outlined or shown to match the original, even when they state the limit and before the model is shared. Not for speed, memory or throughput rewrites of a graph that already compiles (use `sima-model-optimization`), or quantizing and compiling a compatible model (use `sima-model-quantize-compile`).
---

# Model Surgery for SiMa MLA

Use this skill to audit an ONNX graph or make the smallest source-model/ONNX
change required for MLA compatibility or a BoxDecode output contract. Use the
`sima-model-optimization` skill for performance-only rewrites of an otherwise
compatible graph.

## Paths

`<skill-dir>` below is the folder that holds this SKILL.md (for example
`~/.claude/skills/sima-model-surgery` once installed). Files named without it,
such as `references/boxdecode.md`, are relative to that folder. Run the scripts
by their full `<skill-dir>/scripts/...` path so the commands work from the
user's own folder.

## Environment and Platform

Activate the Model Compiler environment before using the ONNX helpers:

```bash
activate-model-compiler
```

The support database's BF16 entries apply to Modalix. If the target is
unspecified, assume Modalix and screen both INT8 and BF16 when that distinction
matters to the request.

## Workflow

1. Identify the requested outcome: audit, compatibility rewrite, BoxDecode
   adaptation, or compilation support.
2. Inspect the source model, exported ONNX, static shapes, dtypes, opset, public
   tensor contracts, and available compiler logs.
3. Run the operator audit and inspect the constraints for every relevant
   operator. This is preliminary screening, not confirmation of MLA placement.
4. Load only the references needed for the graph:
   - `references/boxdecode.md` when outputs will actually feed SiMa BoxDecode;
   - `references/composite_patterns.md` when fusion of a multi-node pattern such
     as RMSNorm matters;
   - `references/compatibility_patterns.md` when an operator form or attribute
     requires a rewrite;
   - `references/operator_database.md` only when maintaining support metadata or
     generated compatibility documentation.
5. For a rewrite, prefer a maintainable source-model change; otherwise make the
   smallest safe ONNX edit.
6. Re-screen the changed graph, run ONNX validation, and compare behavior with
   the original model.
7. Quantize or compile only when the user requested that outcome.

## Operator Audit

```bash
python3 <skill-dir>/scripts/model_surgery_guard.py audit-model \
  --model /abs/path/model.onnx \
  --dtype int8
```

Useful queries:

```bash
python3 <skill-dir>/scripts/model_surgery_guard.py query-op --op Gather
python3 <skill-dir>/scripts/model_surgery_guard.py list-supported --dtype bfloat16
```

The audit checks operator names and precision flags. It cannot establish that
attributes, shapes, opsets, composite patterns, or placement satisfy every MLA
constraint.

For symbolic dimensions, use the static simplifier before screening, then audit
the `.static.sim.onnx` output:

```bash
python3 <skill-dir>/scripts/onnx_static_simplify.py \
  --input /abs/path/model.onnx \
  --output /abs/path/model.static.sim.onnx \
  --replace batch=1
```

Replace `batch` with the model's own symbolic dimension names (one `--replace`
per name, read from the graph inputs) and check that the output reports
`Frozen dimensions:` above 0; with 0 the graph is still dynamic. Add
`--skip-simplify` when `onnxsim` is not installed; it only freezes the
dimensions.

## Rewrite Validation

- Preserve public tensor names, shapes, ordering, dtype, layout, and score
  domain unless the requested contract intentionally changes them.
- Compare the original and modified model on representative inputs. Report the
  numerical tolerance for equivalent rewrites or a task-level metric for an
  intentional output/math change.
- If representative data or compiler placement evidence is unavailable, state
  that limitation explicitly.

## Completion

- An audit delivers findings, applicable constraints, and unresolved placement
  or fusion questions; it does not compile or modify the model.
- A rewrite delivers the modified graph or source change, its public contract,
  repeated screening, and equivalence evidence.
- A compilation-support request continues through the quantize/compile workflow
  and delivers its requested artifacts and verification.
- Requested measured performance work includes baseline and resulting
  measurements; route performance-only graph changes to the
  `sima-model-optimization` skill.
