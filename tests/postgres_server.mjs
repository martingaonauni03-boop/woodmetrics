// PostgreSQL temporal para las pruebas. No se utiliza en la aplicación publicada.
import http from 'node:http';
import fs from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const moduleName = process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href
  : '@electric-sql/pglite';
const { PGlite } = await import(moduleName);
const database = new PGlite();
await database.waitReady;
await database.exec('CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;');
const directory = path.dirname(fileURLToPath(import.meta.url));
const schema = await fs.readFile(path.join(directory, '../supabase/schema.sql'), 'utf8');
const tables = new Set(['users','categories','board_types','formats','clients','settings','orders','pieces']);
const identifier = value => {
  if (!/^[a-z_]+$/.test(value)) throw new Error('Identificador inválido');
  return '"' + value + '"';
};

async function processRequest(request, response) {
  const url = new URL(request.url, 'http://127.0.0.1');
  let input = '';
  for await (const chunk of request) input += chunk;
  const data = input ? JSON.parse(input) : null;

  if (url.pathname === '/__reset' && request.method === 'POST') {
    await database.exec('DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;');
    await database.exec(schema);
    return response.end('{}');
  }
  if (url.pathname === '/__sql' && request.method === 'POST') {
    const result = await database.query(data.sql, data.parameters || []);
    return response.end(JSON.stringify(result.rows));
  }
  if (url.pathname === '/rest/v1/rpc/woodmetrics_import') {
    const result = await database.query('SELECT public.woodmetrics_import($1::jsonb) AS result', [JSON.stringify(data.p_data)]);
    return response.end(JSON.stringify(result.rows[0].result));
  }

  const table = url.pathname.replace('/rest/v1/', '');
  if (!tables.has(table)) { response.statusCode = 404; return response.end('{}'); }
  const parameters = [];
  const conditions = [];
  for (const [column, filter] of url.searchParams) {
    if (['select','order','limit','offset'].includes(column)) continue;
    if (!filter.startsWith('eq.')) throw new Error('Filtro no admitido');
    parameters.push(filter.slice(3));
    conditions.push(identifier(column) + '=$' + parameters.length);
  }
  const where = conditions.length ? ' WHERE ' + conditions.join(' AND ') : '';
  const tableName = 'public.' + identifier(table);
  let result;

  if (request.method === 'GET' || request.method === 'HEAD') {
    if (request.method === 'HEAD') {
      result = await database.query('SELECT count(*) AS count FROM ' + tableName + where, parameters);
      response.setHeader('Content-Range', '*/' + result.rows[0].count);
      return response.end();
    }
    const [column, direction] = (url.searchParams.get('order') || 'id.asc').split('.');
    const order = ' ORDER BY ' + identifier(column) + (direction === 'desc' ? ' DESC' : ' ASC');
    const limit = Number(url.searchParams.get('limit') || 1000);
    const offset = Number(url.searchParams.get('offset') || 0);
    result = await database.query('SELECT * FROM ' + tableName + where + order + ' LIMIT ' + limit + ' OFFSET ' + offset, parameters);
    const select = url.searchParams.get('select') || '*';
    if (select.includes('client_data:clients(name)')) {
      for (const row of result.rows) {
        row.client_data = (await database.query('SELECT name FROM public.clients WHERE id=$1',[row.client_id])).rows[0];
      }
    } else if (select !== '*') {
      result.rows = result.rows.map(row => Object.fromEntries(select.split(',').map(key => [key,row[key]])));
    }
  } else if (request.method === 'POST') {
    const columns = Object.keys(data);
    const values = Object.values(data);
    const placeholders = values.map((value,index) => '$' + (index + 1));
    result = await database.query('INSERT INTO ' + tableName + '(' + columns.map(identifier).join(',') + ') VALUES (' + placeholders.join(',') + ') RETURNING *', values);
  } else if (request.method === 'PATCH') {
    const assignments = [];
    for (const [column,value] of Object.entries(data)) {
      parameters.push(value);
      assignments.push(identifier(column) + '=$' + parameters.length);
    }
    result = await database.query('UPDATE ' + tableName + ' SET ' + assignments.join(',') + where + ' RETURNING *', parameters);
  } else if (request.method === 'DELETE') {
    result = await database.query('DELETE FROM ' + tableName + where + ' RETURNING *',parameters);
  }
  response.end(JSON.stringify(result.rows));
}

const server = http.createServer((request,response) => {
  response.setHeader('Content-Type','application/json');
  processRequest(request,response).catch(error => {
    response.statusCode = 400;
    response.end(JSON.stringify({code:error.code || 'TEST_ERROR',message:error.message}));
  });
});
server.listen(54329, '127.0.0.1', () => console.log('PostgreSQL de pruebas: http://127.0.0.1:54329'));
