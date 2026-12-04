const {test,expect}=require('@playwright/test');
for(const role of ['organization','mentor','beneficiary']){
 test(role+' navigation and responsive layout',async({page})=>{
   const failures=[];page.on('pageerror',e=>failures.push(e.message));
   await page.goto('/');
   await page.getByLabel('Email',{exact:true}).fill(role+'@example.com');
   await page.locator('input[name=password]').fill('Browser-test-only-123');
   await page.locator('form').getByRole('button',{name:'login',exact:true}).click();
   const nav=page.getByRole('navigation',{name:'Workspace'});
   await expect(nav).toBeVisible();
   for(const name of ['programmes','delivery','learning','objectives','returns','notifications','analytics','account']){
     await nav.getByRole('button',{name,exact:true}).click();
     await expect(page).toHaveURL(new RegExp('#'+name+'$'));
     await expect(page.locator('main')).toBeVisible();
     await expect(page.getByRole('alert')).toHaveCount(0);
     expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+2)).toBeTruthy();
   }
   if(role==='organization'){
     await expect(nav.getByRole('button',{name:'invitations'})).toBeVisible();
     await nav.getByRole('button',{name:'programmes',exact:true}).click();
     await page.getByLabel('Title',{exact:true}).fill('Browser programme '+test.info().project.name);
     await page.getByLabel('Description',{exact:true}).fill('Browser integration fixture');
     await page.getByLabel('Budget (ZAR)').fill('500');
     await page.getByRole('button',{name:'Create',exact:true}).click();
     await expect(page.getByText('Saved successfully.')).toBeVisible();
   } else await expect(nav.getByRole('button',{name:'invitations'})).toHaveCount(0);
   await page.reload();await expect(nav).toBeVisible();
   await page.getByRole('button',{name:'Sign out'}).click();
   await expect(page.getByLabel('Email',{exact:true})).toBeVisible();
   expect(failures).toEqual([]);
 });
}
