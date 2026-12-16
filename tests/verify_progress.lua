-- Independent reference codec. The supplied schemas are read locally and never committed.
local sp = require "sproto"
local function read(path)
    local file = assert(io.open(path, "rb"))
    local data = file:read("a")
    file:close()
    return data
end
local client = sp.parse(read(arg[2])):host("package")
local send = client:attach(sp.parse(read(arg[1])))
local commands = {}
local function add(name, body, code)
    local session = #commands + 1
    commands[session] = {name, send("req_"..name, body, session), code or 0}
end
add("loaddata")
add("recruit_hero", {id=50000})
add("hero_upgrade", {id=50000,lev=11})
add("hero_promote_star", {id=50000})
add("hero_upgrade_skill", {id=50000,skillid=500001})
add("hero_set_hint_status", {id=50000,hint=true})
add("barrack_train_soldier", {soldier_id=10100,soldier_num=12,immediate=true})
add("barrack_recruit_soldier", {arr_bid={321}})
add("soldier_dismiss", {id=10100,count=2})
add("barrack_train_soldier", {soldier_id=30100,soldier_num=12,immediate=false})
add("barrack_cancel_train", {bid=323})
add("begin_research", {tid_lev=10011,qid=1})
add("research_complete_immediately", {tid_lev=10011})
add("begin_research", {tid_lev=10012,qid=1})
add("research_stop", {tid_lev=10012})
add("upgrade_building", {bid=301,use_diamond=false,qid=1})
for n, site in ipairs({{302,401},{305,301}}) do
    add("create_furniture", {bid=site[1],conf_fid=site[2]})
    add("upgrade_furniture", {bid=site[1],conf_fid=site[2],add_lv=1})
    add("guide_come_survivor", {option=n})
    add("survivor_send_or_fired", {sid=n,fid_work=site[1]*1000000+site[2],type=1})
end
add("produced_resource_need_update")
add("get_chapter_award", {chapterid=1001}, 1)
for quest=1340001,1340009 do add("get_chapterquest_award", {questid=quest}) end
add("get_chapterquest_award", {questid=1340009}, 1)
add("get_chapter_award", {chapterid=1001})
add("get_chapter_award", {chapterid=1001}, 1)
add("loaddata")
if arg[3] == "generate" then
    local out = assert(io.open(arg[4],"wb"))
    for _, cmd in ipairs(commands) do out:write(string.pack(">s2",cmd[2])) end
    out:close()
    return
end
local bytes, pos, count = read(arg[3]), 1, 0
local seen, events, last = {}, {}, {}
while pos <= #bytes do
    local packet
    packet, pos = string.unpack(">s2",bytes,pos)
    local kind, key, body = client:dispatch(packet)
    count = count+1
    if kind == "RESPONSE" then
        local cmd = commands[key]
        assert(cmd and not seen[key] and body.code == cmd[3], "response "..key.." "..tostring(cmd and cmd[1]))
        seen[key] = body
    else
        last[key] = body
        events[key] = (events[key] or 0) + 1
    end
end
for i,cmd in ipairs(commands) do assert(seen[i],cmd[1]) end
assert(events.notify_game_init==2 and events.notify_shelter_info==2)
assert(seen[2].result.id==50000 and seen[3].result.lev==11 and seen[4].result.star==2)
assert(seen[5].result.skills[500001]==2)
assert(seen[7].barrack.bid==321 and seen[8].map_result[321].soldier_num==12)
assert(seen[12].researchinfo.qid==1 and last.notify_research_complete.tid_lev==10011)
assert(events.notify_hero_update==5 and events.notify_soldier_update==2)
assert(last.notify_soldier_update.type=="del" and last.notify_soldier_update.data[1].count==2)
assert(last.notify_barrack_train_finish.bid==321 and last.notify_barrack_init.first_infantry_train)
assert(not next(last.notify_barrack_init.data))
assert(last.notify_soldier_init.soldier[10100]==10)
assert(last.notify_all_research.researched[1001]==1 and not next(last.notify_all_research.researching))
local hero=last.notify_hero_init.data[50000]
assert(hero.lev==11 and hero.star==2 and hero.skills[500001]==2 and hero.hint)
local prod=last.notify_produced_resource_init.data
assert(events.notify_produced_resource_update==3 and prod[103].workstations[1].fid==302000401)
assert(prod[103].workstations[1].output_after_buff==4 and prod[102].workstations[1].fid==305000301)
local buildings=last.notify_shelter_info.building_info
assert(buildings[329] and buildings[321] and buildings[318] and buildings[327])
assert(buildings[302].base.furniture[302000401].sid_list[1]==1)
assert(buildings[305].base.furniture[305000301].sid_list[1]==2)
assert(last.notify_survivor_info.survivor_list[2].fid_work==305000301)
assert(last.notify_chapterquests.cur_chapter==1002 and last.notify_chapterquests.chapter_award[1001])
assert(last.notify_chapterquests.quests[1340106].progress==2)
assert(events.notify_backpack_update==10 and last.notify_backpack_init.data[1].count==14)
for _,v in ipairs(last.notify_resource_init.data) do assert(v.count==999999999) end
print(("PASS: local progression, %d commands, %d frames, state restored from SQLite"):format(#commands,count))
