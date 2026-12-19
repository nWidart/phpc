import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  site: 'https://nwidart.github.io',
  base: '/phpc',
  trailingSlash: 'always',
  integrations: [starlight({
    title: 'phpc',
    favicon: '/mark.svg',
    social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/nWidart/phpc' }],
    customCss: ['./src/theme.css'],
    sidebar: [
      { label: 'Getting started', items: ['getting-started/install', 'getting-started/check'] },
      { label: 'Tutorials', items: ['tutorials/first-page', 'tutorials/first-compile', 'tutorials/fallback'] },
      { label: 'How-to guides', items: ['guides/web', 'guides/laravel', 'guides/docker',
        'guides/composer', 'guides/symfony',
        'guides/executable', 'guides/bundles', 'guides/extensions', 'guides/audit',
        { label: 'In depth', collapsed: true, items: ['guides/quickstart', 'guides/preview',
          'guides/web-builds', 'guides/web-operations', 'guides/laravel-web', 'guides/docker-builds',
          'guides/composer-builds', 'guides/composer-reachability', 'guides/source-free',
          'guides/embedded', 'guides/standalone', 'guides/compiled-bundles',
          'guides/explicit-extensions', 'guides/profile-guided', 'guides/sdk', 'guides/packages'] }] },
      { label: 'Reference', items: ['reference/commands', 'reference/web', 'reference/builds',
        'reference/launch-modes'] },
      { label: 'Benchmarks', items: [
        { slug: 'reference/benchmarks', label: 'Overview' },
        'benchmarks/timeline',
        { label: 'By workload', items: ['benchmarks/native', 'benchmarks/json',
          'benchmarks/laravel', 'benchmarks/startup', 'benchmarks/runtime'] },
        'benchmarks/methodology',
      ] },
      { label: 'Explanation', items: ['explanation/compiler', 'explanation/performance',
        'explanation/how-it-works',
        { label: 'Compiler internals', collapsed: true, items: ['explanation/function-discovery',
          'explanation/linked-calls', 'explanation/guarded-unions', 'explanation/integer-reductions',
          'explanation/binding-guards', 'explanation/cfg-replay', 'explanation/bounded-reduction',
          'explanation/embedded-arena'] },
        'explanation/roadmap'] },
    ],
  })],
});
