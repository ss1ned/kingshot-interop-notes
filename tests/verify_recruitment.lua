local sp=require "sproto"
local function read(name)
    local f=assert(io.open(name,"rb"))
    local data=f:read("a")
    f:close()
    return data
end
local host=sp.parse(read(arg[2])):host("package")
local send=host:attach(sp.parse(read(arg[1])))
local packets={}
local function cmd(name, data)
    local i=#packets+1
    packets[i]=string.pack(">s2",send("req_"..name,data,i))
end
cmd("loaddata")
cmd("shop_info_array",{arr_id={601,801,101}})
cmd("hero_search_times",{search_type=2,cost_type=1,times=1})
cmd("shop_quick_buy",{id=600002,count=10,use=false,extra={}})
cmd("hero_search_times",{search_type=2,cost_type=2,times=10})
cmd("shop_quick_buy",{id=600002,count=1,use=false,extra={}})
cmd("migrant_get_super_count",{kid=1})
cmd("skin_get_condition_activity_skin",{})
cmd("settings_set_device",{params={"1","local","1","2"}})
cmd("report_userkey",{})
cmd("kitchen_eat_finish",{count=1})
cmd("purchase_queue_time",{qid=2,use_diamond=false,count=1})
cmd("player_self_record")
cmd("survivor_send_or_fired",{sid=1,fid_work=302000401,type=1})
cmd("survivor_work_pause",{sid_list={1},time=1700000000})
cmd("survivor_work_start",{sid=1})
cmd("dorm_bed_obtain",{fid_map={[308000101]=true,[309000101]=true}})
cmd("hunting_tool_obtain",{sid=1})
cmd("loaddata")
if arg[3]=="generate" then
    local f=assert(io.open(arg[4],"wb"))
    f:write(table.concat(packets))
    f:close()
    return
end
local data,pos=read(arg[3]),1
local replies,panels,profiles,heroes,bags,balances=0,0,0,0,0,0
local now,queueTime,epicTime,logins,additions,spent=nil,nil,nil,0,0,0
local function size(map)
    local n=0
    for k in pairs(map) do n=n+1 end
    return n
end
while pos<=#data do
    local packet
    packet,pos=string.unpack(">s2",data,pos)
    local k,key,d=host:dispatch(packet)
    if k=="RESPONSE" then
        replies=replies+1
        assert(key==replies and d.code==(key==10 and 1 or 0))
        if key==2 then
            assert(d.map_info[101] and d.map_info[601] and not d.map_info[801])
        elseif key==3 or key==5 then
            local count=key==3 and 1 or 10
            assert(size(d.sort_reward)==count and d.search_time[2]+171000==(now//86400+1)*86400)
            epicTime=d.search_time[2]
            local total={}
            for i=1,count do
                assert(size(d.sort_reward[i])==3)
                for id,n in pairs(d.sort_reward[i]) do
                    assert(id>0 and n>0)
                    total[id]=(total[id] or 0)+n
                end
            end
            assert(size(total)==(count==1 and 3 or 10))
            for id,n in pairs(total) do assert(d.reward_before_change[id]==n) end
            if key==3 then assert(total[50004]==1) end
        elseif key==4 or key==6 then
            assert(additions-spent==(key==4 and 10 or 1))
            assert(d.result[1].id==600002 and d.result[1].count==(key==4 and 10 or 1))
        elseif key==7 then assert(d.super_count==0)
        elseif key==8 then assert(not next(d.show_skins) and not next(d.sale_type_skins))
        elseif key==9 then assert(d.ver=="")
        elseif key==10 then assert(not d.userkey)
        elseif key==17 then
            assert(d.fid_work_end_time[308000101]>=now+300)
            assert(d.fid_work_end_time[308000101]==d.fid_work_end_time[309000101])
        elseif key==18 then assert(d.work_endtime>=now+40)
        elseif key==16 then assert(d.time>=now)
        elseif key==13 then assert(not next(d.records))
        elseif key==12 then
            queueTime=d.purchased_endtime
            assert(queueTime>=now+900)
        end
    elseif key=="notify_game_init" then
        now=d.servertime
    elseif key=="notify_base_info" then
        logins=logins+1
        assert(d.uid==1 and d.fid==d.uid and d.image==1001 and d.mood==nil and d.upload_image==nil)
    elseif key=="notify_survivor_info" then
        assert(d.guide_selected and size(d.survivor_list)==2)
        local person=d.survivor_list[1]
        assert(person.fid_source==308000101 and not person.fid_ibed and not person.cure_end_time)
        assert(person.fid_work==(logins==2 and 302000401 or nil))
    elseif key=="notify_queue_info" then
        assert(d.queue_map[1].base.purchased_endtime==-1)
        assert(d.queue_map[2].base.purchased_endtime==(queueTime or 0))
    elseif key=="notify_backpack_update" then
        for _,row in pairs(d.data) do
            if row.id==600002 then
                if d.type=="add" then additions=additions+row.count
                else assert(d.type=="del") spent=spent+row.count end
            end
        end
    elseif key=="notify_guide_init" then
        panels=panels+1
        assert(d.data[100101].step>=2 and d.data[600007].step>=1 and d.data[600010].step>=1)
    elseif key=="notify_hero_search_data" then
        profiles=profiles+1
        assert(d.search_time[1]==0 and d.search_time[2]==(epicTime or 0))
        assert(d.total_score==(profiles==1 and 0 or 330))
    elseif key=="notify_hero_init" then
        heroes=heroes+1
        if heroes==2 then assert(d.data[50004] or d.data[1].id==50004) end
    elseif key=="notify_backpack_init" then
        bags=bags+1
        local gain,keys=0,0
        for _,row in pairs(d.data) do
            if row.id==600002 then keys=keys+row.count
            else gain=gain+row.count end
        end
        if bags==1 then assert(gain==0 and keys==5)
        else assert(gain==32 and keys==6) end
    elseif key=="notify_produced_resource_init" or key=="notify_produced_resource_update" then
        assert(size(d.data)==4)
        for _,row in pairs(d.data) do assert(row.count==999999999) end
    elseif key=="notify_resource_init" then
        balances=balances+1
        assert(#d.data==5)
        for _,row in ipairs(d.data) do assert(row.count==999999999) end
    end
end
assert(logins==2 and additions==11 and spent==10)
assert(replies==19 and panels==2 and profiles==2 and heroes==2 and bags==2 and balances==2)
print("PASS: governor, HUD, timed draw, empty extra, gold keys 5 -> 6, 6 city services, restart")
