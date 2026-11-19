import { expect, test } from 'vitest'
import { careerDirectionKeywords, careerDirectionPositions, careerDirectionIntroduction } from './careerProfileSearch'
test('long generated directions retain the full phrase and include searchable job terms', () => {
  expect(careerDirectionKeywords('网络安全信息检测/文本处理研发')).toEqual(['网络安全信息检测/文本处理研发', '网络安全', '网络安全信息检测', '文本处理研发'])
  expect(careerDirectionKeywords('后端/数据库应用开发')).toContain('数据库')
  expect(careerDirectionKeywords('')).toEqual([])
})

test('directions constrain standard job roles rather than incidental JD words', () => {
 expect(careerDirectionPositions('后端开发')).toContain('role:v1:backend')
 expect(careerDirectionPositions('后端开发')).not.toContain('role:v1:security')
 expect(careerDirectionPositions('数据分析')).toEqual(['role:v1:data-analysis'])
 expect(careerDirectionPositions('网络安全信息检测/文本处理研发')).toContain('role:v1:security')
})

test('direction introductions describe actual work for the selected direction', () => {
 expect(careerDirectionIntroduction('后端开发')).toContain('接口和数据库设计')
 expect(careerDirectionIntroduction('网络安全信息检测/文本处理研发')).toContain('字符串匹配')
 expect(careerDirectionIntroduction('数据分析')).toContain('指标设计')
 expect(careerDirectionIntroduction('未知方向')).toBe('')
})
