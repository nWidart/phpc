---
title: Trace Composer dependencies
---

Run this after [Composer installation](../composer-builds/#discovery) to see which files
phpc can connect to an entry point before building.

```sh
phpc discover --reachability path/to/console.php
```

The usual JSON manifest still lists every bundled path in `files`. The optional
`reachability` object splits that inventory into two sorted lists.

- `reached` includes the entry and files connected by recognized references,
  including references inside vendor code.
- `bundled_only` contains everything else, including resources and classes
  that may load dynamically. **Keep these files.** For example, a plugin chosen
  by `new $name()` may appear here even if it runs on every request.

Follow `edges` from the entry using each record's `at` (file and line),
`kind` and `target`. Reaching `vendor/autoload.php` also connects it to
Composer's generated eager file list. These edges use the loader path alone
for `at`. Cycles retain their edges and each file is scanned once.

Check `unresolved` for computed includes, variable class references,
variable calls and `eval`. An unmatched named class includes its `name` and
may belong to PHP itself. Ordinary discovery warnings still cover application
files outside the trace.

## Limits

The scanner reads tokens without loading the application. It follows simple
literal paths rooted at `__DIR__` or `dirname(__DIR__)`, and looks up named
references from `new`, `::`, `extends`, `implements` lists and trait uses in
conventional Composer class maps and PSR-4 directories. It handles simple
imports and aliases. Group imports, custom loaders, PSR-0 without a class map,
reflection and framework dispatch can produce missed or incorrect matches.
References in uncalled methods and conditional branches also count.

This report describes possible file dependencies. It cannot establish runtime
execution or native compilation eligibility. The report itself makes no changes to
packaging, Zend execution or fallback. Omit the flag for the original manifest.

When you use [a binary budget without a trace](../embedded/#static-priorities-without-training),
the builder uses the same scanner for storage decisions. The report follows
the full graph. The builder limits speculative class references to two hops
and also considers eager files declared in package metadata. Both retain
the full inventory.
