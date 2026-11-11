import { expect, test } from 'vitest'
import { birthplaceName, matchBirthplace, provinces } from './birthplace'

test.each([
  ['河南', '河南省'],
  ['河南 郑州', '河南省郑州市'],
  ['郑州/金水区', '河南省郑州市金水区'],
  ['北京海淀', '北京市海淀区'],
  ['湖北仙桃', '湖北省仙桃市'],
  ['东莞', '广东省东莞市'],
  ['广西南宁', '广西壮族自治区南宁市'],
  ['香港', '香港特别行政区'],
])('matches %s to %s', (input, canonical) => {
  expect(birthplaceName(matchBirthplace(input)?.code ?? '')).toBe(canonical)
})

test.each(['', '朝阳区', '河南省朝阳区', '河南郑州某街道', '日本东京', '郑县'])('leaves %s for manual review', input => {
  expect(matchBirthplace(input)).toBeUndefined()
})

test('each dropdown path can be restored from its saved text', () => {
  const pending = [...provinces]
  for (const region of pending) {
    expect(matchBirthplace(birthplaceName(region.code))?.code).toBe(region.code)
    pending.push(...region.children)
  }
  expect(pending).toHaveLength(3212)
})
