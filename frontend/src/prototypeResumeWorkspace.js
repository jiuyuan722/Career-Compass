
import {createApp,h,ref} from 'vue';
import StyledSelect from '/src/StyledSelect.vue';
import ResumeOnboarding from '/src/ResumeOnboarding.vue';
const tick=ref(0);window.addEventListener('prototype-versions',()=>tick.value++);
createApp({setup(){return()=>{tick.value;return h(StyledSelect,{label:'切换简历版本',modelValue:String(selected),options:versions.map((label,value)=>({value:String(value),label})),'onUpdate:modelValue':v=>{selected=Number(v);document.querySelector('#versions').value=v;reset();tick.value++}})}}}).mount('#versionMount');
let uploadApp;
function leaveUpload() {
  uploadApp?.unmount();
  document.querySelector('#uploadPage')?.remove();
  document.querySelector('main').hidden = false;
  document.querySelector('.switcher').hidden = false;
  window.scrollTo(0, 0);
}
window.addEventListener('prototype-upload', () => {
  if (document.querySelector('#uploadPage')) return;
  document.querySelector('main').hidden = true;
  document.querySelector('.switcher').hidden = true;
  const page = document.createElement('main');
  page.id = 'uploadPage';
  document.querySelector('main').after(page);
  uploadApp = createApp({render: () => h(ResumeOnboarding, {
    busy: false, showBack: true, onBack: leaveUpload,
    onUpload: file => {
      versions.unshift(file.name + ' · 演示'); selected = 0;
      renderVersions(); reset(); leaveUpload();
      notify('已选择文件；演示不上传或解析');
    },
    onManual: () => { leaveUpload(); edit(); },
  })});
  uploadApp.mount(page);
  window.scrollTo(0, 0);
});
