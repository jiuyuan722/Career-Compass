import { expect, test } from 'vitest'
import { matchPreparation } from './matchPreparation'
import type { JobMatchDetail } from './api'
const item = (overrides: Partial<JobMatchDetail['items'][number]> = {}): JobMatchDetail['items'][number] => ({ requirement:'Spring Boot',category:'skill',importance:'core',score:60,status:'partial',explanation:'缺少框架实践证据',job_evidence:'使用Spring Boot开发服务',resume_evidence:'Java',...overrides })
test('preparation follows actual gaps and prioritizes core requirements',()=>{
 const advice=matchPreparation([item({importance:'normal',requirement:'SQL'}),item(),item({category:'education'}),item({score:100}),item({status:'conflict'})])
 expect(advice).toHaveLength(2);expect(advice[0].requirement).toBe('Spring Boot');expect(advice[0].learn).toContain('接口测试');expect(advice[0].gap).toBe('缺少框架实践证据')
})
test('no invented gaps when all requirements are fulfilled',()=>expect(matchPreparation([item({score:100})])).toEqual([]))

test('identity and objective conditions do not produce learning advice',()=>{
 expect(matchPreparation([item({objective:true}),item({kind:'identity'})])).toEqual([])
})
