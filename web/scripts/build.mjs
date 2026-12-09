// Portable offline build: compile Vue SFCs and TypeScript into browser ES modules.
// No native bundler is required. Vite remains available for normal development.
import { parse, compileScript, compileStyle } from '@vue/compiler-sfc'
import ts from 'typescript'
import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, rmSync } from 'node:fs'
import { resolve, dirname, extname, relative } from 'node:path'
import { createHash } from 'node:crypto'

const root = resolve(process.argv[2] || resolve(import.meta.dirname, '..'))
const srcRoot = resolve(root, 'src')
const out = resolve(root, 'dist')
const modules = new Map()
const compiled = new Map()
const styles = new Set()
const css = []

const hash = (text) => createHash('sha256').update(text).digest('hex').slice(0, 10)
const relKey = (filePath) => relative(root, filePath).replace(/\\/g, '/')

function collectCss(filePath) {
  if (styles.has(filePath)) return
  styles.add(filePath)
  let text = readFileSync(filePath, 'utf8')
  text = text.replace(/@import\s+['"]([^'"]+)['"];?/g, (_, target) => {
    collectCss(resolve(dirname(filePath), target))
    return ''
  })
  css.push(text)
}

function locate(basePath) {
  for (const candidate of [basePath, basePath + '.ts', basePath + '.vue', resolve(basePath, 'index.ts')]) {
    if (existsSync(candidate) && extname(candidate)) return candidate
  }
  throw new Error('Missing source module: ' + basePath)
}

function emit(filePath) {
  if (modules.has(filePath)) return modules.get(filePath)
  const rel = relKey(filePath)
  const name = hash(rel) + '.js'
  modules.set(filePath, name)
  const source = readFileSync(filePath, 'utf8')
  let code = source
  let scopeHash = ''
  let hasScoped = false

  if (filePath.endsWith('.vue')) {
    const { descriptor, errors } = parse(source, { filename: rel })
    if (errors.length) throw errors[0]
    if (!descriptor.script && !descriptor.scriptSetup) {
      descriptor.script = {
        type: 'script',
        content: 'export default {}',
        loc: { source: '', start: { line: 1, column: 1, offset: 0 }, end: { line: 1, column: 1, offset: 0 } },
      }
    }
    scopeHash = hash(rel)
    hasScoped = descriptor.styles.some((s) => s.scoped)
    code = compileScript(descriptor, {
      id: scopeHash,
      inlineTemplate: true,
      templateOptions: { scoped: hasScoped },
    }).content
    for (const style of descriptor.styles) {
      if (style.scoped || style.content.includes(':deep(') || style.content.includes(':global(')) {
        const compiledStyle = compileStyle({
          source: style.content,
          filename: rel,
          id: `data-v-${scopeHash}`,
          scoped: Boolean(style.scoped),
        })
        if (compiledStyle.errors.length) throw compiledStyle.errors[0]
        css.push(compiledStyle.code)
      } else {
        css.push(style.content)
      }
    }
  }

  code = ts.transpileModule(code, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, verbatimModuleSyntax: false },
  }).outputText

  if (hasScoped && /\bexport\s+default\b/.test(code)) {
    code = code.replace(/\bexport\s+default\b/, 'const __sfc__ =')
    code += `\n__sfc__.__scopeId = "data-v-${scopeHash}";\nexport default __sfc__;\n`
  }

  code = code.replace(/import\s*['"]([^'"]+\.css)['"];?/g, (_, target) => {
    const resolved = target.startsWith('@/') ? resolve(srcRoot, target.slice(2)) : resolve(dirname(filePath), target)
    collectCss(resolved)
    return ''
  })

  code = code.replace(/\b(from\s*|import\s*)(['"])([^'"]+)\2/g, (full, prefix, quote, specifier) => {
    let target
    if (specifier === 'vue') target = 'vue.js'
    else if (specifier === 'vue-router') target = 'vue-router.js'
    else if (specifier.startsWith('@/')) target = emit(locate(resolve(srcRoot, specifier.slice(2))))
    else if (specifier.startsWith('.')) target = emit(locate(resolve(dirname(filePath), specifier)))
    else throw new Error('Unexpected browser dependency: ' + specifier)
    return `${prefix}${quote}./${target}${quote}`
  })

  compiled.set(name, code)
  return name
}

const main = emit(resolve(srcRoot, 'main.ts'))
const vue = readFileSync(resolve(root, 'node_modules/vue/dist/vue.runtime.esm-browser.prod.js'), 'utf8')
const router = readFileSync(resolve(root, 'node_modules/vue-router/dist/vue-router.esm-browser.prod.js'), 'utf8').replace(
  /from\s*(['"])vue\1/g,
  'from "./vue.js"',
)
const stylesheet = css.join('\n')

// Version the entire module graph deterministically using repo-relative module keys.
const version = hash(JSON.stringify([[...compiled].sort(([a], [b]) => a.localeCompare(b)), vue, router, stylesheet]))
const assetsRoot = resolve(out, 'assets')
const assets = resolve(assetsRoot, version)
mkdirSync(assets, { recursive: true })
for (const [name, code] of compiled) writeFileSync(resolve(assets, name), code)
writeFileSync(resolve(assets, 'vue.js'), vue)
writeFileSync(resolve(assets, 'vue-router.js'), router)
writeFileSync(resolve(assets, 'style.css'), stylesheet)

const html = readFileSync(resolve(root, 'index.html'), 'utf8').replace(
  '<script type="module" src="/src/main.ts"></script>',
  `<link rel="stylesheet" href="./assets/${version}/style.css"><script type="module" src="./assets/${version}/${main}"></script>`,
)
// Publish the entry only after its complete set of assets is ready.
writeFileSync(resolve(out, 'index.html'), html)

// Prune stale versioned asset directories so dist/assets/ never bloats across builds.
for (const entry of readdirSync(assetsRoot, { withFileTypes: true })) {
  if (entry.isDirectory() && entry.name !== version) {
    rmSync(resolve(assetsRoot, entry.name), { recursive: true, force: true })
  }
}

console.log(`Built ${modules.size} modules + Vue runtime and router, ${styles.size} stylesheets; version ${version}`)
