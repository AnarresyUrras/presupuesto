export const eur=n=>n.toLocaleString('de-DE',{style:'currency',currency:'EUR'});
export const MN='Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic'.split(' ');
export const PAL=['#31836c','#c6a15a','#667b9e','#b44b53','#8e739e','#6b7280','#a58243','#b77890','#4c8da8','#85945f'];
export const LD=()=>{const d=new Date();return new Date(d-d.getTimezoneOffset()*6e4).toISOString().slice(0,10)};
