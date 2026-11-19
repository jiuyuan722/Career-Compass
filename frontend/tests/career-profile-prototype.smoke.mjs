import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1080}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
for(const variant of ['A','B']){
 await page.goto('http://127.0.0.1:5173/prototype-career-profile.html?variant='+variant);
 await page.screenshot({path:'../.scratch/career-profile-'+variant+'.png',fullPage:true});
 assert.equal(await page.locator('h1').textContent(),'能力画像');
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 if(variant==='A'){assert.equal(await page.getByText('查看简历依据').count(),0);assert.equal(await page.locator('details').count(),0);const detail=page.getByRole('button',{name:'查看后端开发方向详情',exact:true});assert.equal(await detail.textContent(),'查看详情');}
 if(variant==='B'){await page.locator('[data-select="1"]').click();assert.equal(await page.locator('.b-detail h2').textContent(),'数据开发');}
 await page.setViewportSize({width:390,height:844});
 await page.screenshot({path:'../.scratch/career-profile-'+variant+'-mobile.png',fullPage:true});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile overflow '+variant);
 await page.setViewportSize({width:1440,height:1080});
}
await page.getByRole('button',{name:'下一版',exact:true}).click();assert.ok(page.url().endsWith('variant=A'));
await page.keyboard.press('ArrowRight');assert.ok(page.url().endsWith('variant=B'));
await page.goto('http://127.0.0.1:5173/prototype-career-profile.html?variant=C');assert.ok(page.url().endsWith('variant=A'));assert.equal(await page.getByText('经历与证据').count(),0);
assert.deepEqual(errors,[]);
await browser.close();console.log('PASS: 2 desktop + 2 mobile layouts; A evidence removed; C removed; direction selection; switcher; keyboard; no page errors.');
