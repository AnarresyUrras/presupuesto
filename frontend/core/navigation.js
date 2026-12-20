let views;

export function registerViews(renderers) { views=Object.freeze({...renderers}); }

export function tab(n){document.querySelectorAll('.entry-disclosure[open]').forEach(d=>d.open=false);document.querySelectorAll('section').forEach(s=>s.hidden=s.id!=n);
 document.querySelectorAll('nav button').forEach(b=>{const active=b.id==='t-'+(n==='o'?'i':n);b.classList.toggle('on',active);if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
 window.scrollTo(0,0);
 views[n]();}
