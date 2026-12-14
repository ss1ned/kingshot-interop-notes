local sp=require "sproto"
local function read(path)
    local f=assert(io.open(path,"rb"))
    local data=f:read("a")
    f:close()
    return data
end
local client=sp.parse(read(arg[1])):host("package")
for index=2,#arg do
    local data,pos=read(arg[index]),1
    local report,production,balances,login
    while pos<=#data do
        local p
        p,pos=string.unpack(">s2",data,pos)
        local kind,key,body=client:dispatch(p)
        assert(kind=="REQUEST")
        if key=="notify_game_init" then
            assert(not login)
            login=body
        elseif key=="notify_offline_info" then
            assert(not report)
            report=body
        elseif key=="notify_produced_resource_init" then
            production=body.data
        elseif key=="notify_resource_init" then
            assert(not balances and #body.data==5)
            balances=body.data
            for _,item in ipairs(body.data) do assert(item.count==999999999) end
        end
    end
    assert(report and production and balances and login)
    assert(login.logout_ts>0 and login.servertime-login.logout_ts==report.offline_len)
    local n=0
    for id,item in pairs(report.items) do
        assert(item.count==report.offline_len and production[id].count==item.count)
        n=n+1
    end
    print(report.offline_len,n,report.dead_count,report.law_point)
end
