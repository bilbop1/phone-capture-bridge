const statusLine = document.querySelector('p');
fetch('./links.json',{cache:'no-store'}).then(r=>r.json()).then(rows=>{
  const links = rows.map(row=>{
    const u = new URL(row.url);
    if(u.protocol !== 'https:' || u.username || u.password) throw Error();
    const a = document.createElement('a');
    a.href = u.href;
    a.textContent = row.label;
    return a;
  });
  document.querySelector('nav').replaceChildren(...links);
  statusLine.textContent = links.length ? '' : 'No links configured.';
}).catch(()=>statusLine.textContent='Check links.json and use HTTPS destinations.');
