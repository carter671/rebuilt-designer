// node validate.js file.glb -> prints JSON {errors, warnings, infos, hints}
const v = require('gltf-validator'); const fs = require('fs');
const f = process.argv[2]; const data = new Uint8Array(fs.readFileSync(f));
v.validateBytes(data, {maxIssues: 50}).then(r => {
  console.log(JSON.stringify({file: f, errors: r.issues.numErrors, warnings: r.issues.numWarnings, infos: r.issues.numInfos,
    messages: r.issues.messages.filter(m => m.severity <= 1).slice(0, 10).map(m => m.code + ' ' + m.message + ' ' + (m.pointer||''))}));
}).catch(e => { console.log(JSON.stringify({file: f, errors: 1, messages: [String(e)]})); });
