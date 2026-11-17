private import ScalarValues::*;

package DuplicateWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action receiveRequest;
        action validateRequest;
        action rejectRequest;
        action processPayment;
        action reprocessPayment;
        action arrangeShipment;
        action notifyCustomer;

        first start then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        first processPayment then reprocessPayment;
        join parallelJoin;
        first reprocessPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
