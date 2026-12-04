const {defineConfig}=require('@playwright/test');
module.exports=defineConfig({
 testDir:'./tests',testMatch:'browser.spec.cjs',timeout:60000,workers:1,
 use:{baseURL:'https://localhost:8443',ignoreHTTPSErrors:true,trace:'retain-on-failure'},
 projects:[
  {name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:900}}},
  {name:'tablet',use:{browserName:'chromium',viewport:{width:768,height:1024}}},
  {name:'mobile',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true}}
 ]
});
