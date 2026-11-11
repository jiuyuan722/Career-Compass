import snapshot from './china-regions-2025.txt?raw'

type RegionLevel = 'province' | 'city' | 'county'
type Region = { code: string; name: string; level: RegionLevel; parent?: Region; children: Region[] }

// 2025-12-31 snapshot from the National Geographical Names Database, transcribed by areacodes (CC0).
// https://github.com/yescallop/areacodes/blob/2da87e7648f0da7e10dea39e8a613107ed3fe273/data/2025.txt
const regions = new Map<string, Region>()
export const provinces: Region[] = []
for (const row of snapshot.trim().split(/\r?\n/)) {
  const [code, name] = row.split(' ', 2)
  const level = code.endsWith('0000') ? 'province' : code.endsWith('00') ? 'city' : 'county'
  const province = regions.get(code.slice(0, 2) + '0000')
  const city = regions.get(code.slice(0, 4) + '00')
  const parent = level === 'county' ? city ?? province : province
  const region: Region = { code, name, level, parent, children: [] }
  regions.set(code, region)
  if (parent) parent.children.push(region)
  else provinces.push(region)
}

export function birthplaceName(code: string): string {
  const region = regions.get(code)
  if (!region) return ''
  return (region.parent ? birthplaceName(region.parent.code) : '') + region.name
}

const normalize = (value: string) => value.replace(/[\s,，、/／·>＞-]+/g, '')

function names(region: Region): string[] {
  const name = normalize(region.name)
  const short = name.replace(/(?:壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区|自治州|自治县|自治旗|地区|省|市|区|县|盟|旗)$/, '')
  return short !== name && short.length >= 2 ? [name, short] : [name]
}

function prefixes(region?: Region): string[] {
  if (!region) return ['']
  const parents = prefixes(region.parent)
  return [...parents.flatMap(prefix => names(region).map(name => prefix + name)), ...parents]
}

let matches: Map<string, Region | null> | undefined
export function matchBirthplace(value: string): Region | undefined {
  const key = normalize(value)
  if (!key) return
  if (!matches) {
    matches = new Map()
    for (const region of regions.values()) {
      for (const prefix of prefixes(region.parent)) {
        for (const name of names(region)) {
          const alias = prefix + name
          const previous = matches.get(alias)
          matches.set(alias, previous === undefined || previous === region ? region : null)
        }
      }
    }
  }
  return matches.get(key) ?? undefined
}
