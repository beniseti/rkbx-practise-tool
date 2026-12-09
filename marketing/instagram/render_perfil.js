const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:1080,height:1080}});
await p.goto('file://'+__dirname+'/perfil.html');
await p.screenshot({path:__dirname+'/perfil.png'});
// vista previa recortada en círculo, como se ve en IG/FB
await p.evaluate(()=>{document.body.style.clipPath='circle(50%)';document.documentElement.style.background='#fff'});
await p.screenshot({path:__dirname+'/perfil_circulo.png',omitBackground:true});
await b.close();})();
