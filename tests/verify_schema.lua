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
local city = arg[5] == "city"
if city then
    local reload = table.remove(requests)
    local extra = {
        send("req_guide_set_step", {id=5, step=3}, 14),
        send("req_building_record_flag", {flag=12}, 15),
        send("req_stove_combustion_switch", {switch=1, overdrive=1}, 16),
        send("req_create_furniture", {bid=302, conf_fid=401}, 17),
        send("req_upgrade_furniture", {bid=302, conf_fid=401, add_lv=2}, 18),
        send("req_guide_come_survivor", {option=1}, 19),
        send("req_survivor_auto_send_switch", {switch=1}, 20),
        send("req_save_client_data", {data={law_point=17, survivor={
            [1]={sid=1, res601=82.5, res602=73, res603=99, res604=90.25, res607=100}
        }}}, 22),
        send("req_loaddata_4_survivor", nil, 21),
    }
    for _, packet in ipairs(extra) do table.insert(requests, packet) end
    table.insert(requests, reload)
end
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

local function notice(name)
    return next_message("REQUEST", "notify_" .. name)
end

local function population(changed)
    local save = notice("clientsave_data")
    assert(save.data.law_point == (changed and 17 or 0) and save.save_ts > 0)
    if changed then
        local p = save.data.survivor[1]
        assert(p.res601 == 82.5 and p.res602 == 73 and p.res603 == 99)
        assert(p.res604 == 90.25 and p.res607 == 100)
    else assert(not next(save.data.survivor)) end
    local clock = notice("schedule_update")
    assert(clock.qtime_id >= 1 and clock.qtime_id <= 7 and clock.start_time <= clock.server_time)
    local residents = notice("survivor_info")
    assert(residents.riot_data.start_time == 0 and not next(residents.num_map))
    assert(residents.guide_selected == changed and residents.switch == (changed and 1 or 0))
    if changed then
        local first = residents.survivor_list[1]
        assert(first.fid_source == 308000101 and first.fid_ibed == nil and first.cure_end_time == nil and first.img_id == 2 and first.name_id == 1)
    else
        assert(not next(residents.survivor_list))
    end
    assert(notice("offline_info").dead_count == 0)
end

local function world(level, session)
    local init = next_message("REQUEST", "notify_game_init")
    assert(init.servertime > 0 and init.open_time <= init.servertime)
    local user = next_message("REQUEST", "notify_base_info")
    assert(user.nickName == "Offline" and user.uid == 1 and user.stove_lv == level)
    assert(user.kid == 1 and user.fid == user.uid and user.image == 1001 and user.mood == nil and user.glory.point == 0)
    assert(next_message("REQUEST", "notify_vip_info").vip_lv == 0)
    assert(not next(next_message("REQUEST", "notify_backpack_init").data))
    local production = notice("produced_resource_init").data
    for id=102,105 do assert(production[id].count >= 0) end
    local resources = next_message("REQUEST", "notify_resource_init").data
    assert(#resources == 5)
    for i, row in ipairs(resources) do
        assert(row.id == 100+i and row.count == 999999999)
    end
    assert(not next(next_message("REQUEST", "notify_hero_init").data))
    local queue = next_message("REQUEST", "notify_queue_info").queue_map[1]
    assert(queue.base.qtype == 1 and queue.status == 1 and queue.total_time == 0)
    local changed = city and level == 2
    assert(not next(notice("setting_info").data))
    assert(not next(notice("unlock_module_info").module_unlocked))
    local steps = notice("guide_init").data
    if changed then assert(steps[5].step == 3) else assert(not next(steps)) end
    assert(not next(notice("recover_resource_init").data))
    assert(not next(notice("buff_show").map))
    assert(not next(notice("city_item_init").data))
    assert(not next(notice("city_field_effect_init").data))
    assert(notice("law_info").law_info.last_clear_cd_time == 0)
    assert(not next(notice("all_research").researched))
    assert(notice("barrack_init").first_infantry_train == false)
    assert(notice("hospital_init").heal_data.total_time == 0)
    assert(not next(notice("soldier_init").auto_join_prefab.soldier))
    assert(not next(notice("quests").quests))
    assert(notice("dailyquests").stove_lev == level)
    assert(notice("growthquests").quests[1330001].progress == level)
    local chapter = notice("chapterquests")
    assert(chapter.cur_chapter == 1001)
    assert(chapter.quests[1340009].progress == level)
    assert(chapter.quests[1340004].progress == (changed and 1 or 0))
    assert(chapter.quests[1340005].progress == (changed and 1 or 0))
    assert(notice("alliance_init").player.aid==0)
    assert(not next(notice("alliance_member_init").members))
    assert(not next(notice("alliance_member_pos_info").member_list))
    assert(notice("alliance_help_init").alliance_help.help_num==0)
    assert(notice("world_player_init").city_point.x==16)
    assert(notice("world_npc_init").monster_max_lv==0)
    assert(notice("fog_data").map.all_clear==true)
    population(changed)
    local heat = notice("stove_info")
    local town = notice("shelter_info")
    local buildings = town.building_info
    assert(town.flag == (changed and 12 or 0))
    assert(heat.switch == (changed and 1 or 0) and heat.overdrive == heat.switch)
    assert(buildings[301].switch == heat.switch and buildings[301].overdrive == heat.overdrive)
    assert(buildings[301].base.lv == level)
    for bid=302,309 do assert(buildings[bid].base.lv == 1) end
    assert(not next(buildings[306].foods) and buildings[306].production_food_id == 0)
    local bed = buildings[308].base.furniture[308000101]
    assert(bed.base.conf_fid == 101 and bed.base.type == 1)
    assert(buildings[309].base.furniture[309000101].base.lv == 1)
    if changed then
        assert(bed.sid_list[1] == 1)
        assert(buildings[302].base.furniture[302000401].base.lv == 3)
    end
    if session then assert(next_message("RESPONSE", session).code == 0) end
end

local guest = arg[4] == "guest"
world(1, not guest and 10)
if not guest then assert(next_message("RESPONSE", 11).time > 0) end
local result = next_message("RESPONSE", 12)
assert(result.code == 0 and result.qid == 1 and result.expert_reduce_time == 0)
local done = next_message("REQUEST", "notify_building_upgrade_finish")
assert(done.bid == 301 and done.lv == 2)
if city then
    local function ok(id)
        local result = next_message("RESPONSE", id)
        assert(result.code == 0)
        return result
    end
    ok(14)
    assert(ok(15).flag == 12)
    ok(16)
    assert(notice("stove_info").overdrive == 1)
    local bench = ok(17).furniture
    assert(bench.fid == 302000401 and bench.base.type == 24 and bench.base.lv == 1)
    assert(ok(18).lv == 3)
    ok(19)
    assert(notice("survivor_add").survivor_list[1].fid_source == 308000101)
    ok(20)
    ok(22)
    population(true)
    ok(21)
end
world(2, not guest and 13)
assert(pos == #data + 1)
if city then
    print("PASS: TCP city, 13 requests, 94 messages, save reopened, resident, bed, guide, heat, workbench, resources")
elseif guest then
    print("PASS: in-process guest, 76 messages across a restart, level 1 -> 2, five unchanged balances")
else
    print("PASS: TCP, 4 requests, 79 replies/notifications, level 1 -> 2, five unchanged balances")
end
