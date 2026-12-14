import axios, { isAxiosError } from 'axios';
import axiosClient from '@/lib/axiosClient';

export const states = {
  WAITING: 'Chờ tiếp nhận', DOWNLOADED: 'Đã tải tài liệu', DRAFT: 'Đã lưu nháp',
  DONE: 'Hoàn thành', EXPIRED: 'Quá hạn', CANCELLED: 'Đã hủy',
};
export const scopes = { BOTH: 'CV–JD và phỏng vấn', CV: 'CV–JD', INTERVIEW: 'Phỏng vấn' };
export type Preview = {
  id: string; profiles: number; sessions: number; skills: number; conditions: number; turns: number;
  total: number; warnings: string[];
};
export type Batch = Omit<Preview, 'warnings'> & {
  title: string; reviewer: string; email?: string; scope: keyof typeof scopes; notes: string; deadline: string;
  status: keyof typeof states; reviewed: number; revision: number; revoked?: boolean; anonymized: boolean;
  documents: boolean; completed_at?: string;
};
export type Report = {
  id: string;
  rows: { section: string; skill: string; answers: string[]; note: string; row: number }[];
};
export type Check = { total: number; reviewed: number; missing: string[]; revision: number };
export function errorText(error: unknown) {
  return isAxiosError(error) && typeof error.response?.data?.message === 'string'
    ? error.response.data.message : 'Không thể xử lý yêu cầu. Kiểm tra dữ liệu và thử lại.';
}
export const localDate = (date: string) => date.slice(0,10).split('-').reverse().join('/');
const api = '/api/admin/hr-batches';
const config = { baseURL: '/' };
export const listBatches = () => axiosClient.get<Batch[]>(api,config).then(r => r.data);
export const getReports = (id?: string) => axiosClient.get<Report[]>(api+'/report',{...config,params:{id}}).then(r => r.data);
export const preview = (data: unknown) => axiosClient.post<Preview>(api+'/preview', data, config).then(r => r.data);
export const manage = (id: string,action: string,date?: string) =>
  axiosClient.post<{key: string}>(api+'/'+id+'/manage',{action,date},config).then(r => r.data.key);
export const verify = (id: string,link: string,code?: string) =>
  axios.post<{key: string}>('/api/hr-review/'+id+(code ? '/verify':'/otp'),{link,code}).then(r=>r.data.key);
export const info = (id: string,key: string) =>
  axios.get<Batch>('/api/hr-review/'+id,{headers:{'X-HR-Key':key}}).then(r=>r.data);

export function files(id: string,key?: string) {
  const client = key ? axios : axiosClient;
  const path = (key ? '/api/hr-review' : api)+'/'+id;
  const headers = key ? { 'X-HR-Key':key } : {};
  return {
    async download(documents:boolean,filled=false) {
      const r = await client.get<Blob>(path+'/download',{...config,headers,params:{documents,filled},responseType:'blob'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(r.data);
      a.download = (filled?'HR-danh-gia-':'HR-')+id.slice(0,8)+(documents?'.zip':'.xlsx');
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    },
    async submit(file: File,mode:string,revision:number) {
      const data = new FormData();
      data.append('file',file);
      data.append('mode',mode);
      data.append('revision',String(revision));
      const r = await client.post<Check>(path+'/submit',data,{...config,headers:{...headers,'Content-Type':'multipart/form-data'}});
      return r.data;
    },
  };
}
