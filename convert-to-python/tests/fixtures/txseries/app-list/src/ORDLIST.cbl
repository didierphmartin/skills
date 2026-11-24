      $SET SOURCEFORMAT"FREE"
* Order list, the families the runtime provides only: the synthetic ORDLIST of codemap-java's
* tests/fixtures/txseries-app without its ENQ, DEQ and START (interval and task control, not built yet),
* reading into a record copybook. Micro Focus COBOL in free format.
$SET NOTRUNC
identification division.
program-id. ORDLIST.
data division.
working-storage section.
01 ws-key            pic x(8) value low-values.
01 ws-resp           pic s9(8) comp.
01 ws-count          pic s9(4) comp value 0.
01 ws-log.
   05 ws-log-text    pic x(13) value 'ORDERS LISTED'.
   05 ws-log-count   pic 9(4).
copy ORDREC.
copy ORDCOMM.
linkage section.
01 dfhcommarea       pic x(20).
/ Browse the orders file
procedure division.
main-para.
    move dfhcommarea to ord-comm
    exec cics startbr file('ORDERS') ridfld(ws-key) gteq resp(ws-resp) end-exec
    if ws-resp not = dfhresp(normal)
        exec cics dump transaction dumpcode('ORDL') end-exec  *> the program's one diagnostics command
        exec cics return end-exec
    end-if
    perform until ws-resp not = dfhresp(normal)
        exec cics readnext file('ORDERS') into(ord-rec) ridfld(ws-key) resp(ws-resp) end-exec
        if ws-resp = dfhresp(normal)
            add 1 to ws-count
        end-if
    end-perform
    exec cics endbr file('ORDERS') end-exec
    move ws-count to ws-log-count
    exec cics writeq td queue('OLOG') from(ws-log) length(length of ws-log) end-exec
    exec cics xctl program('ORDMENU') commarea(ord-comm) length(length of ord-comm) end-exec.
