-- Lua 5.4 and cloudwu/sproto. Read only the two user-supplied schema texts.
local sp = require "sproto"
local function read(path)
    local file = assert(io.open(path, "rb"))
    local bytes = file:read("a")
    file:close()
    return bytes
end

local c2s = sp.parse(read(arg[1]))
local s2c = sp.parse(read(arg[2]))
assert(c2s:exist_proto("loginauth") and c2s:exist_proto("req_loaddata"))
if arg[3] == "generate" then
    print("Scope: world data only. The client schema also declares loginauth. No SDK login is performed.")
end
local client = s2c:host("package")
local send = client:attach(c2s)
local requests = {
    send("req_loaddata", nil, 10),
    send("req_heartbeat", nil, 11),
    send("req_upgrade_building", {bid=301, use_diamond=false, qid=1}, 12),
    send("req_loaddata", nil, 13),
}
if arg[3] == "generate" then
    local out = assert(io.open(arg[4], "wb"))
    for _,packet in ipairs(requests) do
        out:write(string.pack(">s2", packet))
    end
    out:close()
    return
end

local data = read(arg[3])
local pos = 1
local function next_message(expected_kind, expected_name)
    local packet
    packet, pos = string.unpack(">s2", data, pos)
    local kind, name, body = client:dispatch(packet)
    assert(kind == expected_kind and name == expected_name, tostring(name))
    return body
end

local function world(level, session)
    local init = next_message("REQUEST", "notify_game_init")
    assert(init.servertime > 0 and init.open_time <= init.servertime)
    local user = next_message("REQUEST", "notify_base_info")
    assert(user.nickName == "Offline" and user.uid == 1 and user.stove_lv == level)
    assert(user.kid == 1 and user.mood.icon_id == 0 and user.glory.point == 0)
    assert(next_message("REQUEST", "notify_vip_info").vip_lv == 0)
    assert(not next(next_message("REQUEST", "notify_backpack_init").data))
    assert(not next(next_message("REQUEST", "notify_produced_resource_init").data))
    local resources = next_message("REQUEST", "notify_resource_init").data
    assert(#resources == 5)
    for i, row in ipairs(resources) do
        assert(row.id == 100+i and row.count == 999999999)
    end
    assert(not next(next_message("REQUEST", "notify_hero_init").data))
    local queue = next_message("REQUEST", "notify_queue_info").queue_map[1]
    assert(queue.base.qtype == 1 and queue.status == 1 and queue.total_time == 0)
    local residents = next_message("REQUEST", "notify_survivor_info")
    assert(not next(residents.survivor_list) and residents.riot_data.start_time == 0)
    assert(residents.guide_selected == false and not next(residents.num_map))
    local buildings = next_message("REQUEST", "notify_shelter_info").building_info
    assert(buildings[301].base.lv == level)
    assert(buildings[302].base.lv == 1)
    if session then assert(next_message("RESPONSE", session).code == 0) end
end

local guest = arg[4] == "guest"
world(1, not guest and 10)
if not guest then assert(next_message("RESPONSE", 11).time > 0) end
local result = next_message("RESPONSE", 12)
assert(result.code == 0 and result.qid == 1 and result.expert_reduce_time == 0)
local done = next_message("REQUEST", "notify_building_upgrade_finish")
assert(done.bid == 301 and done.lv == 2)
world(2, not guest and 13)
assert(pos == #data + 1)
if guest then
    print("PASS: in-process guest, 22 messages across a restart, level 1 -> 2, five unchanged balances")
else
    print("PASS: TCP, 4 requests, 25 replies/notifications, level 1 -> 2, five unchanged balances")
end
