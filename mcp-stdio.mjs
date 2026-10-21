#!/usr/bin/env node
/**
 * tdx-finance-mcp — 标准 MCP stdio 服务器适配器
 *
 * 把本插件的 6 个工具（tdx_api_data / tdx_quotes / tdx_kline / tdx_lookup_stock /
 * tdx_screener / tdx_indicator_select）以 Model Context Protocol (stdio) 暴露给
 * 任意 MCP 宿主（Trae / Claude Desktop / Cursor 等）。
 *
 * 配置示例（Trae: MCP 面板手动配置，或项目根 .trae/mcp.json）:
 * {
 *   "mcpServers": {
 *     "tdx-finance-mcp": {
 *       "command": "node",
 *       "args": ["<插件目录>/mcp-stdio.mjs"],
 *       "env": { "TDX_API_TOKEN": "TDX-xxxxxxxx" }
 *     }
 *   }
 * }
 *
 * 协议: JSON-RPC 2.0 over stdio，每行一条消息（MCP stdio 传输）。
 * 日志只写 stderr（带 <-(in) / -(out) trace 便于排查宿主连接问题），stdout 专用于协议。
 */
import { pathToFileURL } from "node:url";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const SERVER_VERSION = "3.3.1";
const __dir = dirname(fileURLToPath(import.meta.url));

// ---- stderr logger (stdout 是协议通道，禁止污染) ----
const log = (...a) => process.stderr.write(`[tdx-finance-mcp] ${a.join(" ")}\n`);

// ---- 加载插件并注册工具 ----
const mod = await import(pathToFileURL(join(__dir, "index.js")).href);
const plugin = mod.default ?? mod.plugin ?? mod;
const tools = {};
plugin.register({
	logger: {
		info: (...a) => log(...a),
		debug: () => {},
		warn: (...a) => log("WARN:", ...a),
		error: (...a) => log("ERROR:", ...a),
	},
	pluginConfig: { tdxApiToken: process.env.TDX_API_TOKEN || process.env.TDX_API_KEY || "" },
	registerTool(t) { tools[t.name] = t; },
});
log(`ready: ${Object.keys(tools).length} tools (${Object.keys(tools).join(", ")})`);

// ---- OpenClaw execute 结果 -> MCP content ----
function toMcpResult(res) {
	if (res == null) return { content: [{ type: "text", text: "(empty)" }] };
	if (typeof res === "string") return { content: [{ type: "text", text: res }] };
	if (Array.isArray(res.content)) {
		return {
			content: res.content.map((c) =>
				typeof c === "string" ? { type: "text", text: c } : { type: c?.type || "text", text: c?.text ?? JSON.stringify(c) }
			),
			...(res.isError ? { isError: true } : {}),
		};
	}
	return { content: [{ type: "text", text: JSON.stringify(res, null, 2) }] };
}

/**
 * 归一化工具 schema：
 * - 严格客户端（如 Trae）要求 inputSchema 根节点 type==="object"；
 *   TypeBox Union（tdx_api_data）根节点是 {anyOf}，需补 type:"object"（其分支均为 object schema，语义不变）。
 * - 超 32KB 的 schema（tdx_api_data 的 anyOf 展开 ~170KB）紧凑化：保留完整路由字典 description，
 *   参数结构换成宽松 object（参数校验由插件内部 execute 的校验/自动推导兜底），
 *   避免 tools/list 单条消息过大被宿主拒绝。
 * - 序列化失败的 schema（循环引用等）退回空 object schema，保证 tools/list 永不因单个工具失败。
 */
const SCHEMA_SIZE_LIMIT = 32 * 1024;

function compactObjectSchema(s) {
	return {
		type: "object",
		...(s.description ? { description: s.description } : {}),
		properties: {
			entry: { type: "string", description: "服务端 entry，如 TdxSharePCCW.tdxf10_gg_gsgk" },
			code: { type: "string", description: "6位证券代码，如 000001" },
			setcode: { type: "string", description: "市场代码 0=深圳 1=上海" },
			fixedTag: { type: "string", description: "F10 固定标签，如 gsgk" },
			tag: { type: "string" },
			arg1: { type: "string" },
			arg2: { type: "string" },
			arg3: { type: "string" },
			mode: { type: "string" },
			rawMode: { type: "string" },
		},
		additionalProperties: true,
	};
}

function toInputSchema(t) {
	const fallback = { type: "object", properties: {} };
	const s = t.parameters && typeof t.parameters === "object" ? t.parameters : null;
	if (!s) return fallback;
	let json;
	try {
		json = JSON.stringify(s);
	} catch (e) {
		log(`schema of ${t.name} not serializable (${e?.message}); using fallback`);
		return fallback;
	}
	if (json.length > SCHEMA_SIZE_LIMIT) {
		const out = compactObjectSchema(s);
		log(`schema of ${t.name} compacted (${json.length} -> ${JSON.stringify(out).length} bytes)`);
		return out;
	}
	if (s.type !== "object") return { type: "object", ...s };
	return s;
}

function toolList() {
	return Object.values(tools).map((t) => ({
		name: t.name,
		description: t.description || t.label || t.name,
		inputSchema: toInputSchema(t),
	}));
}

async function callTool(name, args, callId) {
	const tool = tools[name];
	if (!tool) return { content: [{ type: "text", text: `未知工具: ${name}` }], isError: true };
	try {
		const res = await tool.execute(String(callId), args ?? {}, undefined, () => {});
		return toMcpResult(res);
	} catch (e) {
		log(`tool ${name} failed:`, e?.message || e);
		return { content: [{ type: "text", text: `工具执行失败: ${e?.stack || e}` }], isError: true };
	}
}

// ---- JSON-RPC 消息处理 ----
async function handleMessage(msg, write) {
	// 通知（无 id）: 不响应
	if (msg == null || typeof msg !== "object" || msg.id === undefined || msg.id === null) {
		log("<-", msg?.method || "(unknown notification)");
		return;
	}
	const { id, method, params } = msg;
	log(`<- #${id} ${method}`);

	let result;
	try {
		switch (method) {
			case "initialize": {
				result = {
					protocolVersion: params?.protocolVersion || "2024-11-05",
					capabilities: { tools: { listChanged: false } },
					serverInfo: { name: "tdx-finance-mcp", version: SERVER_VERSION },
				};
				break;
			}
			case "ping":
				result = {};
				break;
			case "tools/list":
				result = { tools: toolList() };
				break;
			case "tools/call": {
				result = await callTool(params?.name, params?.arguments, id);
				break;
			}
			default:
				write({ jsonrpc: "2.0", id, error: { code: -32601, message: `Method not found: ${method}` } });
				return;
		}
		// 先验证可序列化；失败则降级为 isError 结果，绝不丢响应
		let payload;
		try {
			payload = { jsonrpc: "2.0", id, result };
			const bytes = JSON.stringify(payload).length;
			log(`-> #${id} ${method} ok (${bytes} bytes)`);
		} catch (e) {
			log(`serialize #${id} ${method} failed:`, e?.message);
			payload = {
				jsonrpc: "2.0",
				id,
				result: { content: [{ type: "text", text: `响应序列化失败: ${e?.message}` }], isError: true },
			};
		}
		write(payload);
	} catch (e) {
		log(`handler ${method} crashed:`, e?.stack || e);
		write({ jsonrpc: "2.0", id, error: { code: -32603, message: String(e?.message || e) } });
	}
}

// ---- stdio 读写循环 ----
const write = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");
const rl = createInterface({ input: process.stdin, terminal: false });
rl.on("line", (line) => {
	const s = line.trim();
	if (!s) return;
	let msg;
	try { msg = JSON.parse(s); } catch { log("bad json line:", s.slice(0, 120)); return; }
	handleMessage(msg, write).catch((e) => log("dispatch error:", e?.stack || e));
});
rl.on("close", () => process.exit(0));
process.on("SIGINT", () => process.exit(0));
