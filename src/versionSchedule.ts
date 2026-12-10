export interface SavedSlot {date:string;start_time:string|null;end_time:string|null;minutes:number|null}
export interface SavedTask {
  id:string;title:string;subject:string;date:string|null;minutes:number|null;
  slots:SavedSlot[];status:string;overdue:boolean;
}
export interface SavedSchedule {revision:number;current:{id:string;number:number;end_date:string};rows:SavedTask[];overdue:number;done:number}

export function slotLabel(slot:SavedSlot) {
  return slot.start_time&&slot.end_time?slot.start_time+' – '+slot.end_time:'只定日期';
}
export {effort as effortLabel} from './versionComparison';
