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
cmd("shop_quick_buy",{id=600002,count=10,use=false})
cmd("hero_search_times",{search_type=2,cost_type=2,times=10})
cmd("loaddata")
if arg[3]=="generate" then
    local f=assert(io.open(arg[4],"wb"))
    f:write(table.concat(packets))
    f:close()
    return
end
local data,pos=read(arg[3]),1
local replies,panels,profiles,heroes,bags,balances=0,0,0,0,0,0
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
        assert(key==replies and d.code==0)
        if key==2 then
            assert(d.map_info[101] and d.map_info[601] and not d.map_info[801])
        elseif key==3 or key==5 then
            local count=key==3 and 1 or 10
            assert(size(d.sort_reward)==count and d.search_time[2]==0)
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
        elseif key==4 then
            assert(d.result[1].id==600002 and d.result[1].count==10)
        end
    elseif key=="notify_guide_init" then
        panels=panels+1
        assert(d.data[100101].step>=2 and d.data[600007].step>=1 and d.data[600010].step>=1)
    elseif key=="notify_hero_search_data" then
        profiles=profiles+1
        assert(d.search_time[1]==0 and d.search_time[2]==0)
        assert(d.total_score==(profiles==1 and 0 or 330))
    elseif key=="notify_hero_init" then
        heroes=heroes+1
        if heroes==2 then assert(d.data[50004] or d.data[1].id==50004) end
    elseif key=="notify_backpack_init" then
        bags=bags+1
        if bags==2 then
            local gain=0
            for _,row in pairs(d.data) do
                assert(row.id~=600002)
                gain=gain+row.count
            end
            assert(gain==32)
        end
    elseif key=="notify_resource_init" then
        balances=balances+1
        assert(#d.data==5)
        for _,row in ipairs(d.data) do assert(row.count==999999999) end
    end
end
assert(replies==6 and panels==2 and profiles==2 and heroes==2 and bags==2 and balances==2)
print("PASS: four HUD conditions, filtered shop, three single rewards, key purchase, ten draws, restart")
