import { useId, useRef, useState } from 'react';
import { Info } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import type { SkillSort } from '@/hooks/useSkillComparison';

const labels = {
  priority: 'Ưu tiên cải thiện',
  importance_weight: 'Tầm quan trọng với vị trí',
  alignment: 'Trạng thái đối chiếu',
} satisfies Record<SkillSort, string>;

const explanations = {
  priority: 'Hãy xem lại các kỹ năng ở đầu danh sách trước. Thứ tự dựa trên tầm quan trọng với vị trí, mức thành thạo JD yêu cầu và khoảng cách ước tính từ CV. Gợi ý chỉ áp dụng cho cặp CV và JD này.',
  importance_weight: 'Kỹ năng quan trọng nhất với vị trí được xếp lên đầu, kể cả khi CV đã thể hiện kỹ năng đó.',
  alignment: 'Danh sách bắt đầu với kỹ năng CV chưa thể hiện, tiếp theo là kỹ năng có nội dung liên quan và cuối cùng là kỹ năng có nội dung phù hợp.',
};

interface SkillSortControlProps {
  sort: SkillSort;
  onChange: (value: SkillSort) => void;
}

export function SkillSortControl({ sort, onChange }: SkillSortControlProps) {
  const [open, setOpen] = useState(false);
  const helpId = useId();
  const touch = useRef(false);
  return (
    <div className="flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
      <span>Sắp xếp theo</span>
      <div className="flex items-center">
        <Select<SkillSort> items={labels} value={sort} onValueChange={value => value && onChange(value)}>
          <SelectTrigger aria-label="Sắp xếp kỹ năng theo" className="text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="start" alignItemWithTrigger={false} className="min-w-52">
            {Object.entries(labels).map(([value, label]) => (
              <SelectItem key={value} value={value} className="text-xs">{label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Tooltip open={open} onOpenChange={(next, { reason }) => {
          // Mobile browsers may emit a synthetic mouseleave immediately after a tap.
          if (touch.current && reason === 'trigger-hover') return;
          setOpen(next);
        }}>
          <TooltipTrigger type="button" aria-label={`Giải thích cách sắp xếp theo ${labels[sort]}`}
            aria-describedby={open ? helpId : undefined}
            closeOnClick={false}
            onPointerEnter={event => { touch.current = event.pointerType === 'touch'; }}
            onClick={() => setOpen(!open)}
            className="grid size-9 place-items-center rounded-full hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
            <Info size={16} aria-hidden="true" />
          </TooltipTrigger>
          <TooltipContent role="tooltip" id={helpId} align="end" className="max-w-[min(20rem,90vw)] p-3 leading-5">
            {explanations[sort]}
          </TooltipContent>
        </Tooltip>
      </div>
    </div>
  );
}
