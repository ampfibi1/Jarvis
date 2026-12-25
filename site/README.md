# The JARVIS website

Plain files without a build step: `index.html`, `style.css`, `main.js`. The PC and the phone in the demo are a
simulation. Only the water is real: `water.js` is built from the app's own shader and movement. After a change there:

```bash
cd relay && npm ci && npm run site:water
```

To look at it: `python -m http.server 8814 --directory site`, then http://127.0.0.1:8814.
