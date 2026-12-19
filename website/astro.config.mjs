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
      { label: 'Getting started', items: ['getting-started/install'] },
      { label: 'Tutorials', items: ['tutorials/first-page', 'tutorials/first-compile', 'tutorials/fallback'] },
      { label: 'How-to guides', items: ['guides/web', 'guides/laravel', 'guides/docker',
        'guides/composer', 'guides/symfony',
        'guides/executable', 'guides/bundles', 'guides/extensions', 'guides/audit'] },
      { label: 'Reference', items: ['reference/commands', 'reference/web', 'reference/builds'] },
      { label: 'Benchmarks', items: [
        { slug: 'reference/benchmarks', label: 'Overview' },
        'benchmarks/timeline',
        { label: 'By workload', items: ['benchmarks/native', 'benchmarks/json',
          'benchmarks/laravel', 'benchmarks/startup', 'benchmarks/runtime'] },
        'benchmarks/methodology',
      ] },
      { label: 'Explanation', items: ['explanation/compiler', 'explanation/performance'] },
    ],
  })],
});
