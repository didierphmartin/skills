      $SET SOURCEFORMAT"FREE"
* Order list: a synthetic TXSeries program, Micro Focus COBOL in free format. Column 1 is the
* indicator area: an asterisk or a slash makes a comment line, a dollar sign a directive line.
* EXEC CICS LINK PROGRAM('NOTME') END-EXEC (a comment, not a command)
$SET NOTRUNC
identification division.
program-id. ORDLIST.
data division.
working-storage section.
01 ws-key            pic x(8) value low-values.
01 ws-order          pic x(40).
01 ws-resp           pic s9(8) comp.
01 ws-count          pic s9(4) comp value 0.
01 ws-lock           pic x(8) value 'ORDERS'.
01 ws-log.
   05 ws-log-text    pic x(13) value 'ORDERS LISTED'.
   05 ws-log-count   pic 9(4).
copy ORDCOMM.
linkage section.
01 dfhcommarea       pic x(20).
/ Browse the orders file
procedure division.
main-para.
    move dfhcommarea to ord-comm
    exec cics enq resource(ws-lock) length(length of ws-lock) end-exec
    exec cics startbr file('ORDERS') ridfld(ws-key) gteq resp(ws-resp) end-exec
    if ws-resp not = dfhresp(normal)
        exec cics dump transaction dumpcode('ORDL') end-exec  *> the program's one diagnostics command
        exec cics deq resource(ws-lock) length(length of ws-lock) end-exec
        exec cics return end-exec
    end-if
    perform until ws-resp not = dfhresp(normal)
        exec cics readnext file('ORDERS') into(ws-order) ridfld(ws-key) resp(ws-resp) end-exec
        if ws-resp = dfhresp(normal)
            add 1 to ws-count
        end-if
    end-perform
    exec cics endbr file('ORDERS') end-exec
    exec cics deq resource(ws-lock) length(length of ws-lock) end-exec
    move ws-count to ws-log-count
    exec cics writeq td queue('OLOG') from(ws-log) length(length of ws-log) end-exec
    exec cics start transid('ORDP') interval(0) from(ord-comm) length(length of ord-comm) end-exec
    exec cics xctl program('ORDMENU') commarea(ord-comm) length(length of ord-comm) end-exec.
