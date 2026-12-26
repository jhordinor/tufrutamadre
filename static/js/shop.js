"use strict";
const $ = id => document.getElementById(id);
let products = JSON.parse($("initial-products").textContent);
let {whatsapp, categories} = JSON.parse($("initial-config").textContent);
let currentCategory = "all";
let sending = false;
let cart = {};
try {
  const saved = JSON.parse(localStorage.getItem("tfm-cart-v1") || "{}");
  if (saved && typeof saved === "object") {
    for (const [id,q] of Object.entries(saved)) if (/^\d+$/.test(id) && Number.isInteger(q) && q >= 1 && q <= 99) cart[id]=q;
  }
} catch {}
const money = cents => "S/ " + (cents / 100).toFixed(2);
const normalize = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const node = (tag,cls,txt) => {
  const element = document.createElement(tag);
  if (cls) element.className=cls;
  if (txt !== undefined) element.textContent=txt;
  return element;
};
const productEmoji = p => {
  if(p.category==="naturales"){
    if(p.name.includes("manzana"))return "🍎";
    if(p.name.includes("piña"))return "🍍";
    if(p.name.includes("naranja"))return "🍊";
    return "🧃";
  }
  if(p.category==="especiales"){if(p.name.includes("Plátano"))return "🍌";if(p.name.includes("Manzana"))return "🍎";return "🥛";}
  return (categories[p.category] || ["", "🍍"])[1];
};
function save() { try { localStorage.setItem("tfm-cart-v1",JSON.stringify(cart)); } catch {} }
function add(id, amount) {
  const product=products.find(p=>p.id===id);
  if(amount>0 && (!product || !product.available))return;
  const next=Math.min(99,(cart[id]||0)+amount);
  if(next<=0)delete cart[id]; else cart[id]=next;
  save(); renderCart(); renderProducts(); setStatus("");
}
function renderProducts() {
  const container=$("products"), search=normalize($("search").value.trim());
  const shown=products.filter(p=>(currentCategory==="all"||p.category===currentCategory)&&normalize(p.name).includes(search)&&(!$("only-available").checked||p.available));
  $("results").textContent=shown.length+" producto"+(shown.length===1?"":"s");
  container.replaceChildren();
  if(!shown.length){container.append(node("div","empty-result","No encontramos productos con esos filtros."));return;}
  for(const p of shown){
    const card=node("article","product"+(p.available?"":" unavailable"));
    card.dataset.category=p.category;
    const top=node("div","product-top");
    const symbol=node("div","product-symbol",productEmoji(p)); symbol.setAttribute("aria-hidden","true");
    const labels=node("div","product-labels");
    labels.append(node("span","product-category",categories[p.category]?.[0] || ""),node("h3","",p.name));
    top.append(symbol,labels);
    const badge=node("span","availability "+(p.available?"yes":"no"),p.available?"Disponible":"No disponible");
    const bottom=node("div","product-bottom");
    const price=node("span","price"+(p.price_cents===null?" unknown":""),p.price_cents===null?"Por confirmar":money(p.price_cents));
    const button=node("button","add",p.available?(cart[p.id]?"Añadir + ("+cart[p.id]+")":"+ Agregar"):"Agotado");
    button.type="button"; button.disabled=!p.available||cart[p.id]>=99;
    button.setAttribute("aria-label","Agregar "+p.name);
    button.addEventListener("click",()=>add(p.id,1));
    bottom.append(price,button);card.append(top,badge,bottom);container.append(card);
  }
}
function totals() {
 let count=0,total=0,unknown=false,invalid=false;
 for(const [id,q] of Object.entries(cart)){
   const p=products.find(p=>p.id===Number(id));count+=q;
   if(!p || !p.available){invalid=true;continue;}
   if(p.price_cents===null)unknown=true; else total+=p.price_cents*q;
 }
 return {count,total,unknown,invalid};
}
function renderCart(){
  const box=$("cart-items");box.replaceChildren();
  const {count,total,unknown,invalid}=totals();
  $("cart-count").textContent=count;$("mobile-count").textContent=count;
  $("mobile-cart").hidden=!count;
  $("mobile-total").textContent=unknown?"Por confirmar":money(total);
  if(!count){
    const empty=node("div","cart-empty");empty.append(node("span","","🛍️"),node("strong","","Tu carrito está vacío"),node("div","","Agrega tus productos favoritos."));box.append(empty);
  }
  for(const [id,q] of Object.entries(cart)){
    const p=products.find(p=>p.id===Number(id));const row=node("div","cart-row");
    const text=node("div");text.append(node("strong","",p?p.name:"Producto eliminado"));
    text.append(node("small","",!p||!p.available?"Ya no está disponible":p.price_cents===null?"Precio por confirmar":money(p.price_cents*q)));
    const qty=node("div","qty");
    for(const value of [-1,0,1]){
      if(value===0){qty.append(node("span","",String(q)));continue;}
      const b=node("button","",value===-1?"−":"+");b.type="button";
      b.disabled=value===1&&(!p||!p.available||q>=99);
      b.setAttribute("aria-label",(value===-1?"Quitar uno de ":"Agregar uno de ")+(p?.name||"producto"));
      b.addEventListener("click",()=>add(Number(id),value));qty.append(b);
    }
    row.append(text,qty);box.append(row);
  }
  const totalBox=$("cart-total");totalBox.replaceChildren(node("span","",isDelivery()?"Subtotal productos":"Total productos"),node("strong","",unknown?"Por confirmar":money(total)));
  if(unknown && total>0){totalBox.lastChild.append(node("small","",money(total)+" con precio definido"));}
  $("send-order").disabled=!count||invalid||!whatsapp||sending;
  $("cart-note").textContent=!whatsapp?"El negocio aún no ha configurado WhatsApp.":invalid?"Retira los productos agotados para continuar.":"Revisa tu mensaje y confirma el envío en WhatsApp.";
}
function setStatus(text,ok=false){$("order-status").textContent=text;$("order-status").classList.toggle("ok",ok);}
function showCart(){
  if(window.matchMedia("(max-width:760px)").matches){
    $("cart").classList.add("open"); $("mobile-overlay").hidden=false;document.body.style.overflow="hidden";$("cart-close").focus();
  }else $("cart").scrollIntoView({behavior:"smooth",block:"nearest"});
}
function closeCart(){$("cart").classList.remove("open");$("mobile-overlay").hidden=true;document.body.style.overflow="";}
$("cart-open").addEventListener("click",showCart);
$("mobile-cart").addEventListener("click",showCart);
$("mobile-overlay").addEventListener("click",closeCart);
$("cart-close").addEventListener("click",closeCart);
document.addEventListener("keydown",e=>{if(e.key==="Escape")closeCart();});
window.matchMedia("(max-width:760px)").addEventListener("change",closeCart);
function fitVisualViewport(){
  const viewport=window.visualViewport;
  if(!viewport)return;
  const style=$("cart").style;
  if(window.matchMedia("(max-width:760px)").matches && viewport.scale===1){
    style.setProperty("--cart-view-height",Math.floor(viewport.height)+"px");
    style.setProperty("--cart-bottom-gap",Math.max(0,window.innerHeight-viewport.height-viewport.offsetTop)+"px");
  }else{style.removeProperty("--cart-view-height");style.removeProperty("--cart-bottom-gap");}
}
if(window.visualViewport){
  window.visualViewport.addEventListener("resize",fitVisualViewport);
  window.visualViewport.addEventListener("scroll",fitVisualViewport);
  window.addEventListener("resize",fitVisualViewport);
  fitVisualViewport();
}
$("search").addEventListener("input",renderProducts);
$("only-available").addEventListener("change",renderProducts);
$("categories").addEventListener("click",e=>{
 const button=e.target.closest("[data-category]");if(!button)return;
 currentCategory=button.dataset.category;
 document.querySelectorAll(".category").forEach(b=>{b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));});
 renderProducts();
});
document.querySelectorAll(".category").forEach(b=>b.setAttribute("aria-pressed",String(b.classList.contains("active"))));
let deliveryLocation = null;
let locating = false;
let locationRequest = 0;
const isDelivery = () => document.querySelector('input[name="mode"]:checked').value === "delivery";
function locationStatus(text,ok=false){
  const status=$("location-status");
  status.textContent=text;status.hidden=!text;status.classList.toggle("ok",ok);
}
function clearLocation(){
  locationRequest++;locating=false;deliveryLocation=null;
  $("location-selected").hidden=true;
  $("map-preview").removeAttribute("href");
  $("location-accuracy").textContent="";
  $("locate-button").disabled=false;
  $("locate-label").textContent="Usar mi ubicación actual";
  locationStatus("");
}
function captureLocation(){
  if(locating)return;
  if(!window.isSecureContext || !navigator.geolocation){
    locationStatus("El GPS necesita HTTPS y un navegador compatible. Escribe la dirección o pega un enlace de Google Maps.");
    return;
  }
  const id=++locationRequest;
  locating=true;$("locate-button").disabled=true;$("locate-label").textContent="Obteniendo ubicación…";
  locationStatus("Permite el acceso a tu ubicación cuando el navegador te lo solicite.",true);
  const finish=()=>{
    locating=false;$("locate-button").disabled=false;
    $("locate-label").textContent=deliveryLocation?"Actualizar mi ubicación":"Usar mi ubicación actual";
  };
  const fail=error=>{
    if(id!==locationRequest)return;
    finish();
    const messages={1:"No se concedió el permiso de ubicación. Permítelo en el navegador o usa Maps.",
      2:"No pudimos obtener tu ubicación. Activa el GPS o usa Maps.",
      3:"El GPS tardó demasiado. Intenta de nuevo o comparte el enlace de Maps."};
    locationStatus(messages[error?.code]||"No pudimos obtener la ubicación. Usa la dirección o Maps.");
  };
  try{
    navigator.geolocation.getCurrentPosition(position=>{
      if(id!==locationRequest)return;
      const {latitude,longitude,accuracy}=position.coords;
      if(!Number.isFinite(latitude)||!Number.isFinite(longitude)||Math.abs(latitude)>90||Math.abs(longitude)>180){fail({code:2});return;}
      deliveryLocation={lat:latitude,lng:longitude};
      $("map-link").value="";
      const coords=latitude.toFixed(6)+","+longitude.toFixed(6);
      $("map-preview").href="https://www.google.com/maps/search/?api=1&query="+encodeURIComponent(coords);
      $("location-accuracy").textContent=Number.isFinite(accuracy)?"Precisión aproximada: ±"+Math.ceil(accuracy)+" m":"Verifica el punto antes de enviarlo.";
      $("location-selected").hidden=false;
      locationStatus(Number.isFinite(accuracy)&&accuracy>100?"La ubicación es aproximada. Verifica el punto y agrega una referencia.":"",true);
      finish();setStatus("");
    },fail,{enableHighAccuracy:true,timeout:18000,maximumAge:0});
  }catch(error){fail(error);}
}
$("locate-button").addEventListener("click",captureLocation);
$("clear-location").addEventListener("click",clearLocation);
$("map-link").addEventListener("input",()=>{
  if($("map-link").value.trim() && (deliveryLocation||locating)){
    clearLocation();
    locationStatus("Se utilizará el enlace de Maps que pegues.",true);
  }else if(!$("map-link").value.trim())locationStatus("");
});
$("address").addEventListener("input",()=>{
  const address=$("address").value.trim();
  $("open-maps").href=address?"https://www.google.com/maps/search/?api=1&query="+encodeURIComponent(address):"https://www.google.com/maps";
});
function updateDelivery(){
  const delivery=isDelivery();
  $("address-field").hidden=!delivery;
  $("delivery-fee").hidden=!delivery;
  $("address").disabled=!delivery;$("map-link").disabled=!delivery;
  if(!delivery && locating){locationRequest++;locating=false;$("locate-button").disabled=false;$("locate-label").textContent=deliveryLocation?"Actualizar mi ubicación":"Usar mi ubicación actual";locationStatus("");}
  setStatus("");renderCart();
}
document.querySelectorAll('input[name="mode"]').forEach(r=>r.addEventListener("change",updateDelivery));
updateDelivery();
async function refresh(){
 try {
   const response=await fetch("/api/menu",{cache:"no-store"});if(!response.ok)return;
   const data=await response.json();
   if(JSON.stringify(products)!==JSON.stringify(data.products)||whatsapp!==data.whatsapp){
     products=data.products;whatsapp=data.whatsapp;renderProducts();renderCart();
   }
 }catch{}
}
setInterval(refresh,30000);
window.addEventListener("focus",refresh);
$("checkout").addEventListener("submit",async e=>{
 e.preventDefault();if(sending||$("send-order").disabled)return;
 const delivery=isDelivery(), address=$("address").value.trim(), mapLink=$("map-link").value.trim();
 if(delivery && locating){setStatus("Espera a que termine la captura del GPS.");return;}
 if(delivery && !address && !deliveryLocation && !mapLink){
   setStatus("Comparte tu ubicación o escribe una dirección para el delivery.");
   $("address-field").scrollIntoView({behavior:"smooth",block:"nearest"});$("locate-button").focus();return;
 }
 sending=true;$("send-order").disabled=true;setStatus("Preparando el pedido...",true);
 try{
   const response=await fetch("/api/pedido",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":document.querySelector('meta[name="csrf-token"]').content},
     body:JSON.stringify({items:Object.entries(cart).map(([id,quantity])=>({id:Number(id),quantity})),mode:document.querySelector('input[name="mode"]:checked').value,name:$("customer-name").value,address:delivery?address:"",location:delivery?deliveryLocation:null,map_link:delivery?mapLink:"",notes:$("notes").value})});
   const data=await response.json();
   if(!response.ok){setStatus(data.error||"No se pudo preparar el pedido.");await refresh();return;}
   setStatus("Pedido listo. Confirma el envío en WhatsApp.",true);
   window.location.assign(data.url);
 }catch{setStatus("No se pudo conectar. Intenta nuevamente.");}
 finally{sending=false;renderCart();}
});
renderProducts();renderCart();
