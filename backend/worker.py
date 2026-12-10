"""Run separate chat, planning and material-import lanes with restart-safe leases.

Automatic overdue-date moves are paused while that feature is under development.
"""
import asyncio
import json
import os
from dotenv import load_dotenv
from .workflow import run_once
from . import accounts,data_paths,observability,account_queue,deployment,worker_runtime

def lane_name(chat,imports):return 'chat' if chat else 'imports' if imports else 'planning'

async def tenant_work(user_id,conversation_only,import_only):
    from .account_management import details
    with accounts.registry() as con:kind=details(con,user_id)['kind']
    with data_paths.tenant(user_id,kind=kind):
        worked=await run_once(conversation_only=conversation_only,import_only=import_only)
        observability.heartbeat(lane_name(conversation_only,import_only),worked)
        return worked

async def account_pump(conversation_only,import_only=False):
    # Bounded, round-robin per-user work. A slow user's request holds only its slot.
    pending={};cursor=0;lane=lane_name(conversation_only,import_only)
    try:
        while True:
            for uid,(task,version) in list(pending.items()):
                if task.done():
                    try:account_queue.complete(uid,lane,version,task.result())
                    except asyncio.CancelledError:pass
                    except Exception:
                        import logging
                        logging.exception('Account worker operation failed')
                    del pending[uid]
            try:ids=accounts.active_user_ids();waiting=account_queue.waiting(lane)
            except Exception as exc:
                import logging
                logging.warning('Account queue temporarily unavailable: %s',type(exc).__name__)
                await asyncio.sleep(.7);continue
            for uid,(task,_) in list(pending.items()):
                if uid not in ids:task.cancel()
            for user_id,version in waiting:
                if len(pending)>=4:break
                if user_id not in pending:pending[user_id]=(asyncio.create_task(tenant_work(user_id,conversation_only,import_only)),version)
            if ids:
                for _ in range(len(ids)):
                    if len(pending)>=4:break
                    user_id=ids[cursor%len(ids)];cursor+=1
                    if user_id not in pending:pending[user_id]=(asyncio.create_task(tenant_work(user_id,conversation_only,import_only)),None)
            await asyncio.sleep(.7)
    finally:
        for task,_ in pending.values():task.cancel()
        await asyncio.gather(*(task for task,_ in pending.values()),return_exceptions=True)

async def pump(conversation_only,import_only=False):
    while True:
        try:
            worked=await run_once(conversation_only=conversation_only,import_only=import_only)
        except Exception:
            import logging
            logging.exception('Worker operation failed')
            worked=False
        observability.heartbeat(lane_name(conversation_only,import_only),worked)
        await asyncio.sleep(0.2 if worked else 0.7)

async def main():
    if not deployment.production():load_dotenv()
    data_paths.ensure_ready()
    deployment.validate()
    with worker_runtime.store_lock():
        print(json.dumps(dict(event='worker_started',runtime=worker_runtime.record_started())),flush=True)
        lane=account_pump if data_paths.account_mode() else pump
        jobs=[asyncio.create_task(lane(True)),asyncio.create_task(lane(False)),asyncio.create_task(lane(False,True))]
        jobs.append(asyncio.create_task(maintenance_loop()))
        if os.getenv('PLANNER_WORKER_PARENT_PID'):jobs.append(asyncio.create_task(worker_runtime.watch_parent()))
        try:await asyncio.gather(*jobs)
        finally:
            for job in jobs:job.cancel()
            await asyncio.gather(*jobs,return_exceptions=True)


async def maintenance_loop():
    from . import account_management,diagnostics,source_uploads
    import logging
    while True:
        try:
            if data_paths.account_mode():
                await asyncio.to_thread(account_management.maintain)
                await asyncio.to_thread(diagnostics.prune)
                for uid in accounts.active_user_ids():
                    await asyncio.to_thread(diagnostics.clean_legacy,uid)
                    await asyncio.to_thread(source_uploads.prune,data_paths.tenant_database(uid))
            else:
                await asyncio.to_thread(source_uploads.prune,data_paths.database())
        except Exception as exc:logging.warning('Account maintenance deferred: %s',type(exc).__name__)
        await asyncio.sleep(60)

if __name__=='__main__':
    asyncio.run(main())
