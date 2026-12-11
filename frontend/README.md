# Medicine Redistribution AI Frontend

The React/Vite frontend connects to the FastAPI backend. Follow the repository
root [setup guide](../README.md) to configure and run both applications.

From this directory, install the locked dependencies and start the development
server:

```cmd
npm.cmd ci
npm.cmd run dev
```

Set `VITE_API_BASE_URL` in `.env.local` only when the backend is not running at
`http://127.0.0.1:8000`. Check the frontend with `npm.cmd run lint` and
`npm.cmd run build`.
